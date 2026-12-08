"""Packets for each condition, rendered exactly as the v4 harness renders them."""

from __future__ import annotations

from typing import Callable

from ..aev import packet_messages
from ..evidence import EvidenceItem


def condition_messages(export: dict, items: list[dict], token_cap: int,
                       count_tokens: Callable[[str], int]) -> tuple[list[dict], list[str]]:
    """The checkpoint transcript plus this condition's packet (no items: the neutral packet).
    Returns (messages, ids actually included under the v4 token cap)."""
    evidence = [EvidenceItem.model_validate(i) for i in items]
    return packet_messages(export["messages"], evidence, export["index"], token_cap, count_tokens)
