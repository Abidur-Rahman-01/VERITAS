import json, time, urllib.request, subprocess
def post(path, payload):
    r = urllib.request.Request("http://127.0.0.1:8765"+path, data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=900).read())
filler = "def f(x):\n    return x + 1\n" * 900   # ~ long context
for ctx, n in [("short", 400), ("long", 400)]:
    content = "Write a long explanation of Python decorators with many code examples." if ctx=="short" else filler + "\nExplain the code above in detail."
    t=time.time()
    out = post("/generate", {"messages":[{"role":"user","content":content}], "tools":None, "seed":1, "temperature":0.7, "top_p":0.95, "max_new_tokens":n})
    dt=time.time()-t
    print(ctx, "prompt", out["prompt_tokens"], "gen", out["completion_tokens"], f"{dt:.1f}s", f"{out['completion_tokens']/dt:.1f} tok/s")
print(subprocess.run(["nvidia-smi","--query-gpu=memory.used,power.draw","--format=csv"],capture_output=True,text=True).stdout)
