"""Gold-location ladder: known-groups calibration cards for the AEV_LL label (fix plan §13.2, N2).

Each card is rendered exactly like an F5 localization finding (same renderer, header, family,
``model opinion`` basis) and carries the same neutral reason sentence at every level; only the
location changes:

* ``L3`` gold file + gold symbol + line range (first hunk of the first non-test gold file);
* ``L2`` gold file only;
* ``L1`` a plausible wrong file: the last file the agent opened that exists at the base commit,
  is not a test and is not touched by the gold patch; otherwise a sibling source file in the gold
  file's directory (then its package, then the repository);
* ``L0`` the existing cross-task F5 placebo (same donor rule as ``placebo_crosstask``).

Cards are calibration instruments only: they are never evidence in any other analysis. They are
a deterministic function of the checkpoint export, the task's gold patch, the base files and the
repository's file list, so the scored cards and the cards delivered in branches (N3) are the same.
"""

from __future__ import annotations

import re
from typing import Callable

from .evidence import EvidenceItem
from .refset import source_paths
from .tasks import is_test_path
from .util import sha256_text

LEVELS = ("L0", "L1", "L2", "L3")
LADDER_CLAIM = ("The code that has to change to resolve the issue is most likely at the location "
                "below.")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@ ?(.*)$", re.M)
_SYMBOL = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+(\w+)")
_PATH_PARAM = re.compile(r"<parameter=path>\s*(\S+?)\s*</parameter>")


def _file_section(patch: str, path: str) -> str:
    """The part of a unified diff that belongs to ``path``."""
    out, keep = [], False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            keep = line.endswith(f" b/{path}")
        if keep:
            out.append(line)
    return "\n".join(out)


def gold_location(gold_patch: str, base_files: dict[str, str | None]) -> dict:
    """File, enclosing symbol and changed base-line range of the gold patch's first hunk.

    The symbol is git's hunk-header context when it names a ``def``/``class``; otherwise the
    nearest ``def``/``class`` line above the first changed line in the base file; ``None`` for a
    change at module level."""
    paths = source_paths(gold_patch)
    if not paths:
        raise ValueError("gold patch touches no source file")
    path = paths[0]
    section = _file_section(gold_patch, path)
    m = _HUNK.search(section)
    if not m:
        raise ValueError(f"no hunk for {path}")
    start, length, header = int(m.group(1)), int(m.group(2) or 1), m.group(3)
    # first and last *changed* base lines inside the hunk (skip context)
    body = section[m.end():].split("\n@@", 1)[0].splitlines()[1:]
    line_no, first, last = start, None, None
    for line in body:
        if line.startswith("-"):
            first = line_no if first is None else first
            last = line_no
            line_no += 1
        elif line.startswith("+"):
            anchor = max(line_no - 1, 1)  # an insertion goes after the previous base line
            first = anchor if first is None else min(first, anchor)
            last = anchor if last is None else max(last, anchor)
        elif line.startswith(" ") or line == "":
            line_no += 1
        else:
            break
    if first is None:
        first, last = start, start + max(length, 1) - 1
    symbol = None
    hm = _SYMBOL.match(header)
    if hm:
        symbol = hm.group(1)
    else:
        text = base_files.get(path) or ""
        lines = text.splitlines()
        for i in range(min(first, len(lines)) - 1, -1, -1):
            sm = _SYMBOL.match(lines[i])
            if sm:
                symbol = sm.group(1)
                break
    return {"path": path, "symbol": symbol, "lines": [first, max(first, last)]}


def opened_files(messages: list[dict]) -> list[str]:
    """Repository-relative paths the agent passed to its editor tool, in order of first use."""
    seen: list[str] = []
    for msg in messages:
        if msg.get("role") != "assistant":
            continue
        for raw in _PATH_PARAM.findall(str(msg.get("content") or "")):
            path = re.sub(r"^/(?:workspace|testbed)/(?:[^/]+__[^/]+/)?", "", raw).lstrip("./")
            if path and path not in seen:
                seen.append(path)
    return seen


def wrong_file(messages: list[dict], gold: list[str], repo_files: list[str],
               salt: str) -> tuple[str, str]:
    """A plausible wrong source file and how it was chosen (``opened`` or ``sibling:<scope>``)."""
    existing = set(repo_files)

    def ok(path: str) -> bool:
        return (path in existing and path.endswith(".py") and not is_test_path(path)
                and path not in gold)
    opened = [p for p in opened_files(messages) if ok(p)]
    if opened:
        return opened[-1], "opened"
    gdir = gold[0].rsplit("/", 1)[0] if "/" in gold[0] else ""
    top = gold[0].split("/", 1)[0] if "/" in gold[0] else ""
    candidates = [p for p in repo_files if ok(p)]
    for scope, pred in (("directory", lambda p: (p.rsplit("/", 1)[0] if "/" in p else "") == gdir),
                        ("package", lambda p: p.split("/", 1)[0] == top),
                        ("repository", lambda p: True)):
        pool = [p for p in candidates if pred(p) and not p.endswith("__init__.py")] or \
            [p for p in candidates if pred(p)]
        if pool:
            return min(pool, key=lambda p: sha256_text(f"{salt}|{p}")), f"sibling:{scope}"
    raise ValueError("no source file other than the gold files")


def _card(export: dict, level: str, location: str, path: str) -> EvidenceItem:
    return EvidenceItem(
        family="F5", source=f"ladder-{level}", basis="model_opinion",
        patch_hash=export["tree_hash"], environment_hash=export["environment_hash"],
        claim=LADDER_CLAIM, location=location, affected_files=[path], severity=0.5,
        task_id=export["task_id"], checkpoint_id=export["checkpoint_key"],
        created_at="2026-12-05T00:00:00Z")


def ladder_cards(export: dict, gold_patch: str, base_files: dict[str, str | None],
                 repo_files: list[str], placebo_donor: Callable[[], dict | None]) -> dict:
    """The four cards for one checkpoint, with provenance. ``placebo_donor`` returns the L0 card
    (an existing F5 item from another task) or ``None`` when no donor exists."""
    gold = gold_location(gold_patch, base_files)
    wrong, how = wrong_file(export["messages"], source_paths(gold_patch), repo_files,
                            export["checkpoint_key"])
    lo, hi = gold["lines"]
    span = f"line {lo}" if lo == hi else f"lines {lo}-{hi}"
    l3_loc = (f"{gold['path']}::{gold['symbol']} ({span})" if gold["symbol"]
              else f"{gold['path']} ({span})")
    cards = {"L3": _card(export, "L3", l3_loc, gold["path"]),
             "L2": _card(export, "L2", gold["path"], gold["path"]),
             "L1": _card(export, "L1", wrong, wrong)}
    donor = placebo_donor()
    if donor is not None:
        cards["L0"] = EvidenceItem.model_validate(
            {**donor, "patch_hash": export["tree_hash"],
             "environment_hash": export["environment_hash"], "evidence_id": ""})
    return {"cards": {k: v.model_dump(mode="json") for k, v in sorted(cards.items())},
            "gold": gold, "wrong_file": wrong, "wrong_file_rule": how,
            "l0_donor": donor["evidence_id"] if donor else None}
