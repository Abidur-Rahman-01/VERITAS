import json, sys
sys.path.insert(0, "/mnt/d/2110001/VERITAS/src")
from veritas.config import load_config
from veritas.backend import make_backend
from veritas.agent import SYSTEM_PROMPT
from veritas.tools import TOOLS, parse_tool_calls
cfg = load_config("/mnt/d/2110001/VERITAS/configs/swe_bench_lite_3day.yaml")
be = make_backend(cfg.backend)
task = next(json.loads(l) for l in open("/mnt/d/2110001/VERITAS/runs/actor1-lite3d-nf4-v1/tasks.jsonl") if json.loads(l)["instance_id"] == "astropy__astropy-12907")
msgs = [{"role": "system", "content": SYSTEM_PROMPT.format(workdir="/testbed")},
        {"role": "user", "content": f"<issue>\n{task['problem_statement']}\n</issue>"}]
for seed in (1, 2):
    g = be.generate(msgs, TOOLS, seed=seed)
    print("=== seed", seed, "tokens", g.completion_tokens, "finish", getattr(g, "finish_reason", None))
    print(repr(g.text[:1500]))
    print("PARSED calls:", [c.name for c in g.parsed.calls], "errors:", g.parsed.errors)
