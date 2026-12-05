"""Read-only check of v4 AEV scoring on vLLM: for a few checkpoints of a run, build the gold
reference turn and score it with and without one evidence packet; report log-probs, token
counts, edit-token focus sums and the repeatability of an identical request. Writes nothing.
Usage: python check_vllm_score.py CONFIG RUN_DIR [N]
"""
import json
import sys
from pathlib import Path

from veritas.aev import build_references, focus_spec, packet_messages
from veritas.backend import ScoreRequest, make_backend
from veritas.config import load_config
from veritas.evidence import EvidenceItem
from veritas.refset import read_base_files, source_paths
from veritas.sandbox import open_sandbox
from veritas.tools import TOOLS


def main():
    cfg = load_config(sys.argv[1])
    run = Path(sys.argv[2])
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    backend = make_backend(cfg.backend, cfg.server)
    tasks = {json.loads(l)["instance_id"]: json.loads(l) for l in open(run / "tasks.jsonl")}
    from veritas.tasks import Task
    done = 0
    for path in sorted((run / "checkpoints").glob("*.json")):
        export = json.loads(path.read_text())
        if not export.get("items"):
            continue
        task = Task.model_validate(tasks[export["task_id"]])
        refs_patches = {"gold": task.gold_patch}
        sandbox = open_sandbox(cfg.sandbox, task.image, local_source=task.image, setup=task.setup)
        try:
            base = read_base_files(sandbox, sorted(source_paths(task.gold_patch)))
        finally:
            sandbox.close()
        refs = build_references(base, export["diff"], refs_patches, "edit")
        if not refs:
            continue
        ref = refs[0].message
        items = [EvidenceItem.model_validate(i) for i in export["items"]]
        neutral, _ = packet_messages(export["messages"], [], export["index"], 1500,
                                     backend.count_tokens)
        one, _ = packet_messages(export["messages"], items[:1], export["index"], 1500,
                                 backend.count_tokens)
        spec = focus_spec(ref)
        res = backend.score([ScoreRequest(neutral, ref, TOOLS, spec), ScoreRequest(one, ref, TOOLS, spec),
                             ScoreRequest(neutral, ref, TOOLS, spec)])
        ctx = backend.count_tokens("".join(str(m["content"]) for m in export["messages"]))
        print(json.dumps({
            "checkpoint": path.stem, "context_tokens~": ctx, "family": items[0].family,
            "neutral": [res[0].logprob, res[0].n_tokens, res[0].error],
            "with_item": [res[1].logprob, res[1].n_tokens, res[1].error],
            "aev_per_token": (res[1].logprob - res[0].logprob) / max(1, res[0].n_tokens),
            "repeat_abs_diff": abs(res[2].logprob - res[0].logprob),
            "focus": res[0].focus,
        }))
        done += 1
        if done >= n:
            break


if __name__ == "__main__":
    main()
