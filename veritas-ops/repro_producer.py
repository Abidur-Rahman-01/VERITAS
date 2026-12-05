"""Replay the F5/F6 producer prompt on a stored checkpoint and show the raw reply."""
import json, sys, urllib.request
sys.path.insert(0, "/mnt/d/2110001/VERITAS/src")
from veritas.producers import extract_json
from veritas.util import truncate_middle
RUN = "/mnt/d/2110001/VERITAS/runs/actor1-lite3d-nf4xml-v1"
def post(p, d):
    r = urllib.request.Request("http://127.0.0.1:8765"+p, data=json.dumps(d).encode(), headers={"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=900).read())
key = sys.argv[1]
ck = json.load(open(f"{RUN}/checkpoints/{key}.json"))
task = next(json.loads(l) for l in open(f"{RUN}/tasks.jsonl") if json.loads(l)["instance_id"] == ck["task_id"])
instr = {"F5": 'Locate the fault. JSON keys: "file" (path), "function" (name or ""), "root_cause" (one or two sentences).',
         "F6": 'Propose a repair plan. JSON key: "plan" (list of at most 4 short steps).'}
for fam in sys.argv[2:]:
    prompt = (f"Issue:\n{truncate_middle(task['problem_statement'], 4000)}\n\n"
              f"Current patch (may be empty or wrong):\n{truncate_middle(ck['diff'], 4000) or '(none)'}"
              f"\n\nFailing related tests:\n(none observed)\n\nPython files:\n(omitted in repro)\n\n{instr[fam]}\n"
              "Reply with one JSON object and nothing else.")
    msgs = [{"role": "system", "content": "You are a careful software debugging assistant."},
            {"role": "user", "content": prompt}]
    out = post("/generate", {"messages": msgs, "tools": None, "seed": ck["seed"], "temperature": 0.0, "max_new_tokens": 400})
    text = out.get("text", out)
    print("=====", fam, "completion_tokens", out.get("completion_tokens"), "finish", out.get("finish_reason"))
    print(str(text)[:1500])
    print("--> extract_json:", extract_json(str(text)))
