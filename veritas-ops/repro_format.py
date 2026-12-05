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
cmd = 'grep -rn "isnull" /testbed/django/db/models/lookups.py'
pre = "Let me find where the isnull lookup is defined.\n\n"
cands = {
 "hermes_json": pre + '<tool_call>\n' + json.dumps({"name":"execute_bash","arguments":{"command":cmd}}) + '\n</tool_call>',
 "flat_json":   pre + '<tool_call>\n' + json.dumps({"name":"execute_bash","command":cmd}) + '\n</tool_call>',
 "xml_in_tag":  pre + '<tool_call>\n<function=execute_bash>\n<parameter=command>\n' + cmd + '\n</parameter>\n</function>\n</tool_call>',
 "xml_bare":    pre + '<function=execute_bash>\n<parameter=command>\n' + cmd + '\n</parameter>\n</function>',
}
reqs = [{"messages":msgs,"reference":{"role":"assistant","content":c},"tools":TOOLS} for c in cands.values()]
res = post("/score", {"requests":reqs})["results"]
for (k,_),r in zip(cands.items(),res):
    print(f"{k:12s} total={r['logprob']:.2f} n={r['n_tokens']} per_token={r['logprob']/r['n_tokens']:.3f}")
print(json.dumps([t["function"]["name"] for t in TOOLS]), json.dumps(TOOLS[0])[:400])
