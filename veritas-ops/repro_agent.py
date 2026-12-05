import json, sys
sys.path.insert(0, "/mnt/d/2110001/VERITAS/src")
from veritas.config import load_config
from veritas.study import Study
from veritas.agent import Agent, initial_state
cfg = load_config("/mnt/d/2110001/VERITAS/configs/swe_bench_lite_3day.yaml")
cfg = cfg.model_copy(update={"agent": cfg.agent.model_copy(update={"max_steps": int(sys.argv[2]) if len(sys.argv)>2 else 6})})
st = Study.__new__(Study); st.cfg = cfg
from veritas.backend import make_backend
be = make_backend(cfg.backend)
from veritas.tasks import Task
task = Task.model_validate(next(json.loads(l) for l in open("/mnt/d/2110001/VERITAS/runs/actor1-lite3d-nf4xml-v1/tasks.jsonl") if json.loads(l)["instance_id"] == sys.argv[1]))
from veritas.sandbox import open_sandbox
sb = open_sandbox(cfg.sandbox, task.image, local_source=task.image)
try:
    state = initial_state(task.problem_statement, sb.workdir, sb)
    res = Agent(be, sb, cfg.agent, cfg.cost, None, 10).run(state)
finally:
    sb.close()
print("TERMINATION", res.termination, "steps", res.state.step)
msgs = res.state.messages
for i, m in enumerate(msgs):
    if m["role"] == "user" and m["content"].startswith("Your reply did not contain"):
        print("==== FAILED REPLY at msg", i, "len", len(msgs[i-1]["content"]))
        print(msgs[i-1]["content"][-1500:])
