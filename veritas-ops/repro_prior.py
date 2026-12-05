import json, urllib.request
def post(p, d):
    r = urllib.request.Request("http://127.0.0.1:8765"+p, data=json.dumps(d).encode(), headers={"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=900).read())
task = next(json.loads(l) for l in open("/mnt/d/2110001/VERITAS/runs/actor1-lite3d-nf4-v1/tasks.jsonl") if json.loads(l)["instance_id"] == "django__django-11905")
sysmsg = ("You are OpenHands agent, a helpful AI assistant that can interact with a computer to solve tasks. "
          "You have tools: execute_bash (parameter: command), str_replace_editor (parameters: command, path, "
          "old_str, new_str, file_text, view_range, insert_line), finish.")
msgs = [{"role":"system","content":sysmsg},
        {"role":"user","content":"<uploaded_files>\n/testbed\n</uploaded_files>\nI've uploaded a python code repository in the directory /testbed. Consider the following issue description:\n\n<issue_description>\n"+task["problem_statement"]+"\n</issue_description>\n\nCan you help me implement the necessary changes?"}]
for seed in (1,2,3):
    out = post("/generate", {"messages":msgs,"tools":None,"seed":seed,"temperature":0.7,"top_p":0.95,"max_new_tokens":300})
    print("=== seed", seed); print(out["text"][-600:])
