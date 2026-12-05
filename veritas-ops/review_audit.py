"""Read-only audit of existing v2 labels for reviewer questions (writes nothing)."""
import json, sys, glob
import numpy as np
run = sys.argv[1]
items, zero_pack, cks = [], 0, []
for f in sorted(glob.glob(f"{run}/labels/*.json")):
    d = json.load(open(f))
    rows = d["rows"]
    for r in rows:
        if r["kind"] in ("item_single",) and r["key"] and not r["included_ids"]:
            zero_pack += 1
    fam_rows = {tuple(r["key"]): r for r in rows if r["kind"] == "family_subset"}
    for r in rows:
        if r["kind"] == "family_subset" and r["key"] and not r["included_ids"]:
            zero_pack += 1
    for it in d["items"]:
        if it["aev_single"] is not None:
            items.append(it["aev_single"])
    s = d.get("summary")
    if s and len(d["families"]) >= 2:
        singles = {f: fam_rows[(f,)]["aev_ll"] for f in d["families"]}
        signs = {np.sign(v) for v in singles.values()}
        cks.append(dict(mixed=len(signs) > 1, best=tuple(s["best_subset"]), full=tuple(d["families"]),
                        inter=s["interaction"], singles=singles, vfull=s["value_full"],
                        nf=len(d["families"]), bestv=s["best_value"]))
a = np.array(items)
print(f"items={len(a)} exact_zero={int((a==0).sum())} empty_rendered_packets={zero_pack}")
print(f"mean={a.mean():.4f} median={np.median(a):.4f} share<=0={np.mean(a<=0):.3f}")
for d_ in (0.001, 0.005, 0.01, 0.02, 0.05):
    print(f" delta={d_}: share<-d={np.mean(a<-d_):.3f} share>+d={np.mean(a>d_):.3f}")
print("quantiles 5/25/50/75/95:", np.round(np.quantile(a, [.05, .25, .5, .75, .95]), 4))
n = len(cks); prop = [c for c in cks if c["best"] and c["best"] != c["full"]]
print(f"\nckpts>=2 fam={n}; best proper non-empty={len(prop)}")
print(f" of those, mixed-sign singles={sum(c['mixed'] for c in prop)}; same-sign singles={sum(not c['mixed'] for c in prop)}")
# additive prediction: best subset under additivity = families with positive single
add_ok = 0
for c in prop:
    add_best = tuple(sorted(f for f, v in c["singles"].items() if v > 0))
    add_ok += add_best == tuple(sorted(c["best"]))
print(f" best subset == additive prediction (positive singles): {add_ok}/{len(prop)}")
inter = np.array([c["inter"] for c in cks]); vf = np.array([abs(c["vfull"]) for c in cks])
print(f" interaction (full - sum singles): median={np.median(inter):.4f} mean={inter.mean():.4f} "
      f"share<0={np.mean(inter<0):.3f}; median |inter|/sum|singles|="
      f"{np.median([abs(c['inter'])/max(1e-9,sum(abs(v) for v in c['singles'].values())) for c in cks]):.3f}")
