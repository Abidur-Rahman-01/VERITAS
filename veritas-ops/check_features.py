"""Read-only check: hidden-state features on the HF server for the longest checkpoints of a run.
Usage: python check_features.py CONFIG RUN_DIR [N]"""
import json
import sys
import time
from pathlib import Path

from veritas.agent import CheckpointState
from veritas.backend import make_backend
from veritas.config import load_config
from veritas.evidence import EvidenceItem
from veritas.features import hidden_features


def main():
    cfg = load_config(sys.argv[1])
    run = Path(sys.argv[2])
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    cfg.backend.generate_url = None  # features only: everything via the HF server
    cfg.backend.score_url = None
    backend = make_backend(cfg.backend, cfg.server)
    exports = []
    for path in (run / "checkpoints").glob("*.json"):
        e = json.loads(path.read_text())
        if e.get("items"):
            size = sum(len(str(m["content"])) for m in e["messages"])
            exports.append((size, path.stem, e))
    for size, key, e in sorted(exports, reverse=True)[:n]:
        view = CheckpointState(index=e["index"], step=e["step"], tree_hash=e["tree_hash"],
                               diff=e["diff"], messages=e["messages"],
                               remaining_credits=e["remaining_credits"],
                               recent_logprobs=e["recent_logprobs"])
        items = [EvidenceItem.model_validate(i) for i in e["items"]]
        t = time.time()
        hidden, _ = hidden_features(backend, view, items, 1500, backend.count_tokens)
        tokens = backend.count_tokens("".join(str(m["content"]) for m in e["messages"]))
        ok = [h is not None for h in hidden]
        print(json.dumps({"checkpoint": key, "context_tokens~": tokens, "items": len(items),
                          "ok": ok, "seconds": round(time.time() - t, 1)}))


if __name__ == "__main__":
    main()
