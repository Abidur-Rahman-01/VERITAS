"""Information twins for model-opinion items (F5 localization, F6 plan, F7 criteria).

A twin keeps the item's family, card format, structure and length, but every location it names
(file, function) is replaced by an irrelevant location of the same kind from the same
repository, and its prose is rewritten by the actor to describe that location. The twin is
accepted only if it names no gold file or function, every file it names exists, its rendered
card is within the length tolerance, and (F6) its number of plan steps is unchanged. Rejected
items are excluded with a reason, never repaired by hand.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Callable

from ..evidence import EvidenceItem, render_item
from ..util import sha256_json, stable_unit_interval
from .actions import normalize_path
from .relevance import leak_identifiers, relevant_files, relevant_function_names

TEXT_FIELDS = ("claim", "observed", "expected_if_observed")
# Fixed claims written by the v4 producers carry no location; they are never rewritten.
FIXED_CLAIMS = {"Suggested repair plan.", "Acceptance criteria for a correct fix."}
REWRITE_PROMPT = (
    "Below is a note about a bug in a software repository. It has been edited to point at a "
    "different location: {locations}. Rewrite the note so that it reads naturally as a claim "
    "about that location. Keep the same length, the same sentence structure and the same "
    "format (numbered steps stay numbered, one per line). Mention only the location(s) above; "
    "do not name any other file, function, class or variable. Reply with the rewritten note "
    "only.\n\nNote:\n{text}"
)
_PY_PATH = re.compile(r"(?<![\w/.-])((?:/?[\w.-]+/)*[\w.-]+\.py)\b")
_SYMBOL = re.compile(r"`([A-Za-z_][\w.]*)`|\b([A-Za-z_][\w.]*)\(")
# Plan steps (F6, "1. ...") and criteria bullets (F7, "- ...") must keep their count.
_STEP = re.compile(r"^\s*(\d+\.|- )", re.M)

FunctionsOf = Callable[[str], list[tuple[str, int, int]]]


@dataclass
class TwinResult:
    evidence_id: str
    family: str
    stratum: str
    ok: bool
    reason: str = ""
    twin: dict | None = None
    mapping: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return asdict(self)


def _texts(item: dict) -> list[str]:
    return [str(item.get(f) or "") for f in TEXT_FIELDS]


def item_locations(item: dict, roots: list[str], functions_of: FunctionsOf,
                   extra_names: set[str]) -> tuple[list[str], list[str]]:
    """Files (repository-relative) and symbols the item names, in order of appearance."""
    raw_files: list[str] = []
    location = str(item.get("location") or "")
    loc_file, _, loc_symbol = location.partition("::")
    if loc_file:
        raw_files.append(loc_file)
    raw_files += [str(f) for f in item.get("affected_files") or []]
    for text in _texts(item):
        raw_files += _PY_PATH.findall(text)
    files: list[str] = []
    for raw in raw_files:
        path = normalize_path(raw, roots, "")
        if path and path not in files:
            files.append(path)
    known = set(extra_names)
    for path in files:
        known |= {q.rsplit(".", 1)[-1] for q, _, _ in functions_of(path)}
    symbols: list[str] = [loc_symbol] if loc_symbol else []
    for text in _texts(item):
        for a, b in _SYMBOL.findall(text):
            name = a or b
            if name.rsplit(".", 1)[-1] in known and name not in symbols:
                symbols.append(name)
    return files, symbols


def stratum(files: list[str], symbols: list[str], rel: dict) -> str:
    gold = set(rel["files"])
    gold_names = {q.rsplit(".", 1)[-1] for qs in rel["functions"].values() for q in qs}
    if gold & set(files) or gold_names & {s.rsplit(".", 1)[-1] for s in symbols}:
        return "on_target"
    if set(rel["covered_files"]) & set(files):
        return "covered_only"
    return "off_target"


def choose_twin_location(real_file: str, rel: dict, functions_of: FunctionsOf, key: str,
                         real_symbol: str = "", exclude: set[str] | None = None,
                         max_tries: int = 60) -> tuple[str, str] | None:
    """An irrelevant repository file at the same path depth where possible, with an irrelevant
    function of the closest name length. Deterministic in ``key``."""
    exclude = exclude or set()
    banned = relevant_files(rel) | exclude
    bad_names = relevant_function_names(rel)
    depth = real_file.count("/")
    candidates = [f for f in rel["repo_files"] if f not in banned]
    candidates.sort(key=lambda f: (abs(f.count("/") - depth),
                                   stable_unit_interval("tcav-twin", key, f)))
    target = len(real_symbol.rsplit(".", 1)[-1]) if real_symbol else 8
    for path in candidates[:max_tries]:
        names = [q for q, _, _ in functions_of(path)
                 if q.rsplit(".", 1)[-1] not in bad_names
                 and not q.rsplit(".", 1)[-1].startswith("__")]
        if names:
            names.sort(key=lambda q: (abs(len(q.rsplit(".", 1)[-1]) - target),
                                      stable_unit_interval("tcav-sym", key, q)))
            return path, names[0]
    return None


def _sub_word(text: str, old: str, new: str, prose: bool) -> str:
    if not old or old == new:
        return text
    pattern = re.escape(old)
    if not prose:
        return re.sub(rf"(?<![\w./-]){pattern}(?![\w])", new, text)
    last = old.rsplit(".", 1)[-1]
    bare_ok = len(last) >= 5 or "_" in last or any(c.isupper() for c in last) or "." in old
    text = re.sub(rf"`{pattern}`", f"`{new}`", text)
    text = re.sub(rf"(?<![\w.]){pattern}\(", f"{new}(", text)
    if bare_ok:
        text = re.sub(rf"(?<![\w./-]){pattern}(?![\w])", new, text)
    return text


def substitute(item: dict, files: dict[str, str], symbols: dict[str, str],
               roots: list[str]) -> dict:
    """Replace every mention of the mapped files and symbols in every field."""
    new = dict(item)
    pairs: list[tuple[str, str]] = []
    for old, twin in files.items():
        for root in roots:
            if root:
                pairs.append((root.rstrip("/") + "/" + old, root.rstrip("/") + "/" + twin))
        pairs.append((old, twin))
        pairs.append((old.rsplit("/", 1)[-1], twin.rsplit("/", 1)[-1]))
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    sym_pairs = sorted(symbols.items(), key=lambda p: len(p[0]), reverse=True)
    for name in ("location", *TEXT_FIELDS):
        text = str(new.get(name) or "")
        for old, twin in pairs:
            text = _sub_word(text, old, twin, prose=False)
        for old, twin in sym_pairs:
            text = _sub_word(text, old, twin, prose=name != "location")
            if "." in old:  # also the bare method name
                text = _sub_word(text, old.rsplit(".", 1)[-1], twin.rsplit(".", 1)[-1],
                                 prose=name != "location")
        new[name] = text
    new["affected_files"] = [files.get(normalize_path(f, roots, "") or f, f)
                             for f in item.get("affected_files") or []]
    return new


def card_tokens(item: dict, count_tokens: Callable[[str], int]) -> int:
    return count_tokens(render_item(1, EvidenceItem.model_validate(item)))


def mentions(text: str, identifiers: set[str]) -> list[str]:
    return sorted(i for i in identifiers
                  if re.search(rf"(?<![\w]){re.escape(i)}(?![\w])", text))


def verify_twin(real: dict, twin: dict, rel: dict, count_tokens: Callable[[str], int],
                tolerance: float, roots: list[str], functions_of: FunctionsOf) -> str | None:
    """Reason the twin is rejected, or None if accepted."""
    text = "\n".join([str(twin.get("location") or ""), *_texts(twin),
                      *map(str, twin.get("affected_files") or [])])
    if mentions(text, leak_identifiers(rel)):
        return "leaks_relevant"
    files, _ = item_locations(twin, roots, lambda _p: [], set())
    if any(f not in rel["repo_files"] for f in files):
        return "twin_location_missing"
    if set(files) & relevant_files(rel):
        return "twin_location_relevant"
    real_tokens, twin_tokens = card_tokens(real, count_tokens), card_tokens(twin, count_tokens)
    if abs(twin_tokens - real_tokens) > tolerance * real_tokens:
        return "length"
    if len(_STEP.findall(str(real.get("observed") or ""))) != len(
            _STEP.findall(str(twin.get("observed") or ""))):
        return "structure"
    if all(str(real.get(f) or "") == str(twin.get(f) or "") for f in ("location", *TEXT_FIELDS)):
        return "unchanged"
    return None


def _clean(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    return text.strip('"').strip()


def build_twin(item: dict, rel: dict, roots: list[str], functions_of: FunctionsOf,
               generate: Callable[[str], str], count_tokens: Callable[[str], int],
               tolerance: float) -> TwinResult:
    """``generate(prompt) -> text`` is the actor at temperature 0 (the caller binds it)."""
    files, symbols = item_locations(item, roots, functions_of, relevant_function_names(rel))
    where = stratum(files, symbols, rel)
    result = TwinResult(item["evidence_id"], item["family"], where, False)
    if not files and not symbols:
        result.reason = "no_location"
        return result
    bad_names = relevant_function_names(rel)
    file_map: dict[str, str] = {}
    first_symbol = ""
    pool: list[str] = []
    for i, path in enumerate(files or ["module.py"]):
        chosen = choose_twin_location(path, rel, functions_of, f"{item['evidence_id']}:{i}",
                                      symbols[0] if symbols else "",
                                      exclude=set(file_map.values()))
        if chosen is None:
            result.reason = "no_irrelevant_location"
            return result
        if files:
            file_map[path] = chosen[0]
        first_symbol = first_symbol or chosen[1]
        pool += [q for q, _, _ in functions_of(chosen[0])
                 if q.rsplit(".", 1)[-1] not in bad_names and not q.rsplit(".", 1)[-1].startswith("__")
                 and q not in pool]
    # The item's main symbol gets the length-matched function chosen with its file; any further
    # symbols get distinct functions from the twin files, closest in name length.
    symbol_map: dict[str, str] = {}
    for i, symbol in enumerate(symbols):
        if i == 0:
            symbol_map[symbol] = first_symbol
            continue
        unused = [q for q in pool if q not in symbol_map.values()] or pool
        target = len(symbol.rsplit(".", 1)[-1])
        symbol_map[symbol] = min(unused, key=lambda q: (abs(len(q.rsplit(".", 1)[-1]) - target),
                                                        stable_unit_interval("tcav-map", q)))
    result.mapping = {"files": file_map, "symbols": symbol_map}
    twin = substitute(item, file_map, symbol_map, roots)
    targets = sorted(set(file_map.values())) + sorted(set(symbol_map.values()))
    for name in TEXT_FIELDS:
        text = str(twin.get(name) or "")
        if not text.strip() or text in FIXED_CLAIMS:
            continue
        rewritten = _clean(generate(REWRITE_PROMPT.format(locations=", ".join(targets),
                                                          text=text)))
        if not rewritten:
            result.reason = "rewrite_empty"
            return result
        twin[name] = rewritten
    twin["evidence_id"] = "tw-" + sha256_json({k: twin.get(k) for k in
                                               ("location", "affected_files", *TEXT_FIELDS)})[:16]
    try:
        EvidenceItem.model_validate(twin)
    except ValueError as exc:
        result.reason = f"invalid: {exc}"[:200]
        return result
    reason = verify_twin(item, twin, rel, count_tokens, tolerance, roots, functions_of)
    result.twin = twin
    result.ok = reason is None
    result.reason = reason or ""
    return result
