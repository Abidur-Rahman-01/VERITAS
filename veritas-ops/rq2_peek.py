"""Read-only: compute RQ2 from the run directory and print it (writes nothing)."""
import json, sys
from pathlib import Path
from veritas.analysis import rq2
from veritas.util import read_jsonl
run = Path(sys.argv[1])
tasks = {r["instance_id"]: r["repo"] for r in read_jsonl(run / "tasks.jsonl")}
r = rq2(run, tasks, 2000)
r.pop("points", None)
print(json.dumps(r, indent=1, default=str))
