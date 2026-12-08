"""Information twins for observed families F1-F4 (spec section 6.2).

A twin is built by the v4 producers themselves, run on tests that fail at this tree but never
execute a gold function, so its card has exactly the real item's format. The candidate tests
come from test files that do not mention a gold module, are run with the producers' own pytest
command, and each failing test is traced; any test that calls a gold function is discarded.

Per family: F1 = the failure line of such a test; F2 = its traceback (no frame in a gold file);
F3 = a failing/passing pair from such a file, both outcomes confirmed by a re-run; F4 = locals
on the failing test's path (variable count within one of the real item's).
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Callable

from ..evidence import EvidenceItem
from ..producers import LOCATION, ProducerContext, Producers, TestRun
from ..sandbox import Sandbox
from ..tasks import is_test_path
from ..util import stable_unit_interval, truncate_middle
from .relevance import leak_identifiers, touches_gold, trace_tests
from .twins import TwinResult, card_tokens, mentions, stratum

OBSERVED = ("F1", "F2", "F3", "F4")
_TEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$")


@dataclass
class IrrelevantFailures:
    run: TestRun | None = None
    failing: list[str] = field(default_factory=list)  # verified: fail, never call gold code
    candidates: list[str] = field(default_factory=list)
    reason: str = ""


def gold_stems(rel: dict) -> list[str]:
    stems = []
    for path in rel["files"]:
        p = PurePosixPath(path)
        stem = p.parent.name if p.stem == "__init__" else p.stem
        if stem and stem not in stems:
            stems.append(stem)
    return stems


def find_irrelevant_failures(sandbox: Sandbox, producers: Producers, rel: dict, key: str,
                             max_files: int, max_failures: int,
                             timeout: int) -> IrrelevantFailures:
    listing = sandbox.git("ls-files -- '*.py'").output.splitlines()
    tests = [p for p in listing if is_test_path(p) and _TEST_FILE.search(p)]
    f2p_files = {t.split("::")[0] for t in rel.get("fail_to_pass", [])}
    excluded = set(f2p_files)
    stems = gold_stems(rel)
    if stems:
        pattern = shlex.quote("|".join(re.escape(s) for s in stems))
        hits = sandbox.git(f"grep -l -w -E {pattern} -- '*.py'").output.splitlines()
        excluded |= {h.strip() for h in hits}
    candidates = sorted((t for t in tests if t not in excluded),
                        key=lambda t: stable_unit_interval("tcav-observed", key, t))[:max_files]
    out = IrrelevantFailures(candidates=candidates)
    if not candidates:
        out.reason = "no_unrelated_test_files"
        return out
    out.run = producers.run_tests(candidates)
    for test in out.run.failed:
        if len(out.failing) >= max_failures:
            break
        status, hits = trace_tests(sandbox, [test], timeout)
        if status == "ok" and not touches_gold(hits, rel):
            out.failing.append(test)
    if not out.failing:
        out.reason = "no_irrelevant_failing_test"
    return out


def _restricted(run: TestRun, failing: str, keep_passed: bool = False) -> TestRun:
    outcomes = {failing: run.outcomes[failing]}
    if keep_passed:
        path = failing.split("::")[0]
        outcomes.update({t: o for t, o in run.outcomes.items()
                         if o == "PASSED" and t.split("::")[0] == path})
    return TestRun(run.command, 1, run.output, run.seconds, outcomes, dict(run.messages))


def _fit_length(real: dict, twin: dict, count_tokens: Callable[[str], int],
                tolerance: float) -> dict | None:
    """Truncate the twin's output (middle) until its card is within tolerance of the real
    card; None if it is too short (outputs are never padded with invented text)."""
    target = card_tokens(real, count_tokens)
    twin = dict(twin)
    for _ in range(12):
        tokens = card_tokens(twin, count_tokens)
        if tokens < target * (1 - tolerance):
            return None
        if tokens <= target * (1 + tolerance):
            return twin
        observed = str(twin.get("observed") or "")
        if len(observed) < 40:
            return None
        excess = (tokens - target) / max(tokens, 1)
        twin["observed"] = truncate_middle(observed, int(len(observed) * (1 - excess) * 0.97))
    return None


def _frames_in(text: str, files: set[str]) -> bool:
    for line in text.splitlines():
        match = LOCATION.match(line.strip())
        if match and match.group(1).lstrip("./") in files:
            return True
    return False


def _confirms(producers: Producers, expected: dict[str, str]) -> bool:
    rerun = producers.run_tests(list(expected))
    return all((rerun.outcomes.get(t) in ("FAILED", "ERROR")) == (o in ("FAILED", "ERROR"))
               for t, o in expected.items())


def _local_count(item: dict) -> int:
    return len([x for x in str(item.get("observed") or "").splitlines() if x.strip()])


def build_observed_twin(real: dict, rel: dict, failures: IrrelevantFailures,
                        producers: Producers, ctx: ProducerContext,
                        count_tokens: Callable[[str], int], tolerance: float) -> TwinResult:
    files = [f for f in [str(real.get("location") or "").split("::")[0].split(":")[0],
                         *map(str, real.get("affected_files") or [])] if f]
    where = stratum(files, [], rel)
    if set(real.get("tests") or []) & set(rel.get("fail_to_pass", [])):
        where = "on_target"
    result = TwinResult(real["evidence_id"], real["family"], where, False)
    family = real["family"]
    if family == "F1" and not (real.get("tests") and str(real["claim"]).startswith("Test ")):
        result.reason = "f1_variant_not_twinnable"
        return result
    if not failures.failing or failures.run is None:
        result.reason = failures.reason or "no_irrelevant_failing_test"
        return result
    gold = set(rel["files"])
    leaks = leak_identifiers(rel)
    reasons: list[str] = []
    ranked = sorted(failures.failing, key=lambda t: abs(
        len(failures.run.messages.get(t, "")) - len(str(real.get("observed") or ""))))
    for test in ranked:
        run = _restricted(failures.run, test, keep_passed=family == "F3")
        builder = {"F1": producers._f1, "F2": producers._f2, "F3": producers._f3,
                   "F4": producers._f4}[family]
        made = builder(ctx, run)
        if not made:
            reasons.append("producer_no_item")
            continue
        twin = made[0].model_dump(mode="json")
        if family == "F2" and _frames_in(twin["observed"], gold):
            reasons.append("frame_in_gold_file")
            continue
        if family == "F4" and abs(_local_count(twin) - _local_count(real)) > 1:
            reasons.append("structure")
            continue
        text = "\n".join(str(twin.get(k) or "") for k in ("claim", "location", "observed"))
        if mentions(text, leaks):
            reasons.append("leaks_relevant")
            continue
        fitted = _fit_length(real, twin, count_tokens, tolerance)
        if fitted is None:
            reasons.append("length")
            continue
        expected = {t: failures.run.outcomes[t] for t in twin.get("tests") or [test]
                    if t in failures.run.outcomes}
        if not _confirms(producers, expected):
            reasons.append("rerun_mismatch")
            continue
        fitted["evidence_id"] = ""
        fitted = EvidenceItem.model_validate(fitted).model_dump(mode="json")
        fitted["evidence_id"] = "tw-" + fitted["evidence_id"][3:]
        result.twin, result.ok = fitted, True
        result.mapping = {"twin_test": test}
        return result
    result.reason = reasons[0] if reasons else "no_irrelevant_failing_test"
    return result
