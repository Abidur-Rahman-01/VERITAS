import json, sys
d = json.load(open(sys.argv[1]))
f = lambda x: "–" if x is None else (f"{x:.3f}" if isinstance(x, float) else ("[" + ", ".join(f"{v:.3f}" for v in x) + "]" if isinstance(x, list) and x and isinstance(x[0], float) else str(x)))
r1 = d["rq1"]
print("RQ1 items", r1["n_items"], "ckpts", r1["n_checkpoints"], "tasks", r1["n_tasks"])
print(" harm all", f(r1["harm_rate"]), f(r1["harm_rate_ci95"]))
for t in ("observed", "model_opinion"):
    print(f" harm {t}", r1.get(f"harm_rate_{t}_n"), f(r1.get(f"harm_rate_{t}")), f(r1.get(f"harm_rate_{t}_ci95")))
for k, v in r1["by_family"].items():
    print(f"  {k} n={v['n']} harm={f(v['harm_rate'])} mean={f(v['mean_aev'])}")
print(" H1b", {k: (f(v) if isinstance(v, (float, list)) else v) for k, v in r1["non_monotonicity"].items()})
print("RQ3")
for k, v in sorted(d["rq3"].items(), key=lambda kv: -kv[1]["auroc"]):
    print(f"  {k:18s} auroc={f(v['auroc'])} ci={f(v.get('auroc_ci95') or v.get('null_ci95'))} p_null={f(v.get('p_null'))} pairwise={f(v.get('pairwise_accuracy'))}")
print(" contrasts (probe_full - x): delta, ci, p_boot, p_holm")
for k, v in d["rq3_contrasts"].items():
    print(f"  {k:36s} {f(v['delta_auroc'])} {f(v['ci95'])} {f(v.get('p_boot'))} {f(v.get('p_holm'))}")
print(" repo CV", {k: (f(v.get("auroc")) if isinstance(v, dict) else v) for k, v in d["rq3_repository_cv"].items()})
print("POLICIES")
for k, v in d["offline_policies"].items():
    if k.startswith("_"):
        print(" ", k, v if not isinstance(v, dict) else {a: f(b) for a, b in v.items()}); continue
    print(f"  {k:30s} val={f(v['mean_value'])} ci={f(v['ci95'])} -ALL={f(v['minus_ALL'])} ci={f(v['minus_ALL_ci95'])} oracle_share={f(v['share_of_oracle'])} harm={f(v['harm_share'])}")
print("MEM", {k: f(v) for k, v in (d.get("memorization") or {}).items()})
