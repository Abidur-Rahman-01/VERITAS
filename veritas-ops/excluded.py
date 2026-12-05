import json, collections, sys, subprocess
run = sys.argv[1]
G = [json.loads(l) for l in open(f"{run}/gold.jsonl")]
have = set(subprocess.run(["docker", "images", "--format", "{{.Repository}}"], capture_output=True,
                          text=True).stdout.split())
missing = set(open("/home/user/veritas-logs/missing.txt").read().split())
reasons = collections.Counter()
for g in G:
    st = g["grade"]["status"]
    if st == "resolved":
        continue
    t = g["task_id"]
    img = f"swebench/sweb.eval.x86_64.{t.replace('__', '_1776_')}".lower()
    err = (g["grade"].get("error") or g["grade"].get("message") or "")[:160]
    key = (st, img in have, err.split(":")[0][:60])
    reasons[key] += 1
    if reasons[key] <= 2:
        print(st, t, "image_local=", img in have, "| in missing.txt=", any(t in m or img in m for m in missing), "|", err)
print()
for k, v in reasons.most_common():
    print(v, k)
print("grade keys:", list(G[0]["grade"].keys()))
