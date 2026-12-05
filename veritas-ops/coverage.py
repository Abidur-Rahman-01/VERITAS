import json, collections, sys
run = sys.argv[1]
T = [json.loads(l) for l in open(f"{run}/tasks.jsonl")]
G = {json.loads(l)["task_id"]: json.loads(l)["grade"]["status"] for l in open(f"{run}/gold.jsonl")}
R = [json.loads(l) for l in open(f"{run}/collect.jsonl")]
repo = lambda t: t.split("__")[0]
allr = collections.Counter(repo(t["instance_id"]) for t in T)
ok = collections.Counter(repo(t) for t, s in G.items() if s == "resolved")
bad = collections.Counter(repo(t) for t, s in G.items() if s != "resolved")
done = collections.Counter(repo(r["task_id"]) for r in R)
print("tasks", len(T), "gold", dict(collections.Counter(G.values())), "collected", len(R),
      "unique", len({r["task_id"] for r in R}))
print(f"{'repo':22s} {'lite':>4s} {'valid':>5s} {'excluded':>8s} {'collected':>9s}")
for k in sorted(allr, key=lambda k: -allr[k]):
    print(f"{k:22s} {allr[k]:4d} {ok[k]:5d} {bad[k]:8d} {done[k]:9d}")
