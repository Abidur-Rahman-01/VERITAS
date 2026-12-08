"""Gold-hint ladder (positive control, T1): three F5-format cards that differ only in location.

L3 = gold file + gold function, L2 = gold file only, L1 = an irrelevant location chosen by the
twin rule. All share one fixed claim template; shorter cards are padded with a neutral clause so
the rendered cards are equal in length within the tolerance.
"""

from __future__ import annotations

from typing import Callable

from ..evidence import EvidenceItem
from .relevance import leak_identifiers
from .twins import FunctionsOf, card_tokens, choose_twin_location, mentions

LADDER_TEMPLATE = ("The problem is most likely in {location}. "
                   "Inspect it before editing other files.")
PAD_WORDS = "No other location was examined at this checkpoint.".split()


def _card(location: str, file: str, export: dict, pad: list[str]) -> dict:
    claim = LADDER_TEMPLATE.format(location=location)
    if pad:
        claim += " " + " ".join(pad)
    return EvidenceItem(
        family="F5", source="tcav-ladder", basis="model_opinion",
        patch_hash=export["tree_hash"], environment_hash=export.get("environment_hash", ""),
        claim=claim, location=location, affected_files=[file],
        task_id=export["task_id"], checkpoint_id=export["checkpoint_key"],
    ).model_dump(mode="json")


def ladder_cards(rel: dict, functions_of: FunctionsOf, count_tokens: Callable[[str], int],
                 export: dict, tolerance: float) -> dict[str, dict] | str:
    """{"L3", "L2", "L1"} -> EvidenceItem dict, or the reason the ladder cannot be built."""
    gold = next(((f, names[0]) for f in rel["files"] for names in [rel["functions"].get(f)]
                 if names), None)
    if gold is None:
        return "no_gold_function"
    gold_file, gold_function = gold
    irrelevant = choose_twin_location(gold_file, rel, functions_of, export["checkpoint_key"],
                                      gold_function)
    if irrelevant is None:
        return "no_irrelevant_location"
    locations = {"L3": (f"{gold_file}::{gold_function}", gold_file),
                 "L2": (gold_file, gold_file),
                 "L1": (f"{irrelevant[0]}::{irrelevant[1]}", irrelevant[0])}
    cards = {k: _card(loc, f, export, []) for k, (loc, f) in locations.items()}
    target = max(card_tokens(c, count_tokens) for c in cards.values())
    for key, (loc, f) in locations.items():
        pad: list[str] = []
        while card_tokens(cards[key], count_tokens) < target * (1 - tolerance / 2) \
                and len(pad) < 4 * len(PAD_WORDS):
            pad.append(PAD_WORDS[len(pad) % len(PAD_WORDS)])
            cards[key] = _card(loc, f, export, pad)
    lengths = [card_tokens(c, count_tokens) for c in cards.values()]
    if max(lengths) - min(lengths) > tolerance * max(lengths):
        return "length"
    l1_text = cards["L1"]["claim"] + " " + cards["L1"]["location"]
    if mentions(l1_text, leak_identifiers(rel)):
        return "l1_leaks_relevant"
    return cards
