"""PARA paraphrases for agents that have no v4 scorer run: the v4 procedure
(``veritas.variants``: same prompt, acceptance rule, per-item seed, greedy decoding), written
to the TCAV run dir. The paraphraser is the agent itself, as in v4."""

from __future__ import annotations

import re

from ..backend import Backend
from ..util import atomic_write_json, read_json
from ..variants import PARAPHRASE_PROMPT, _rank, paraphrase_ok
from .store import Store


def own_paraphrase(store: Store, backend: Backend, item: dict) -> dict | None:
    cache = store.path("paraphrases", f"{item['evidence_id']}.json")
    if cache.exists():
        record = read_json(cache)
    else:
        record = {"evidence_id": item["evidence_id"], "fields": {}}
        for field in ("claim", "expected_if_observed"):
            original = item.get(field) or ""
            if not original.strip():
                continue
            gen = backend.generate(
                [{"role": "user", "content": PARAPHRASE_PROMPT.format(text=original)}], None,
                seed=int(_rank("paraphrase", item["evidence_id"])[:8], 16),
                temperature=0.0, max_new_tokens=min(400, 2 * len(original) // 3 + 64))
            text = re.sub(r"<think>.*?</think>", "", gen.text, flags=re.S).strip()
            record["fields"][field] = {"original": original, "rewritten": text,
                                       "ok": paraphrase_ok(original, text)}
        atomic_write_json(cache, record)
    fields = record["fields"]
    if not fields or not all(f["ok"] for f in fields.values()):
        return None
    new = dict(item)
    for name, f in fields.items():
        new[name] = f["rewritten"]
    return new
