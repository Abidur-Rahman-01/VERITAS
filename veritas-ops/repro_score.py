import json, sys, urllib.request
sys.path.insert(0, "/mnt/d/2110001/VERITAS/src")
from veritas.agent import SYSTEM_PROMPT
from veritas.tools import TOOLS
def post(p, d):
    r = urllib.request.Request("http://127.0.0.1:8765"+p, data=json.dumps(d).encode(), headers={"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=900).read())
task = next(json.loads(l) for l in open("/mnt/d/2110001/VERITAS/runs/actor1-lite3d-nf4-v1/tasks.jsonl") if json.loads(l)["instance_id"] == "django__django-11905")
msgs = [{"role":"system","content":SYSTEM_PROMPT.format(workdir="/testbed")},
        {"role":"user","content":f"<issue>\n{task['problem_statement']}\n</issue>"}]
for tools in (TOOLS, None):
    g = post("/generate", {"messages":msgs,"tools":tools,"seed":5,"temperature":0.0,"top_p":1.0,"max_new_tokens":120})
    s = post("/score", {"requests":[{"messages":msgs,"reference":{"role":"assistant","content":g["text"]},"tools":tools}]})["results"][0]
    print("tools" if tools else "no-tools", "gen mean_logprob", round(g["mean_logprob"],3), "n", g["completion_tokens"],
          "| score per_token", round(s["logprob"]/max(1,s["n_tokens"]),3), "n", s["n_tokens"], s["error"])
    print(repr(g["text"][:200]))
