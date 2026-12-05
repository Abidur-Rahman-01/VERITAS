"""Scratch copy of the v1 pilot for an end-to-end smoke test of the downstream phases
(validate, cross-label, report --other, analyze) on real data. Never touches v1 or v2."""
import json, shutil, sys, yaml
from pathlib import Path
ROOT = Path("/mnt/d/2110001/VERITAS")
SRC = ROOT / "runs/actor1-lite3d-nf4xml-v1"
DST = ROOT / "runs/smoke-v1"
if DST.exists():
    shutil.rmtree(DST)
(DST / "checkpoints").mkdir(parents=True)
for name in ("tasks.jsonl", "tasks_manifest.json", "gold.jsonl", "split.json", "collect.jsonl",
             "self_judge.jsonl", "memorization.jsonl"):
    shutil.copy(SRC / name, DST / name)
shutil.copytree(SRC / "base_files", DST / "base_files")
labels = sorted(SRC.glob("labels/*.json"))
pick = [p.stem for p in labels if len(json.load(open(p))["items"]) >= 2][:4]
for sub, ext in (("checkpoints", "json"), ("labels", "json"), ("features", "npz")):
    (DST / sub).mkdir(exist_ok=True)
    for k in pick:
        shutil.copy(SRC / sub / f"{k}.{ext}", DST / sub / f"{k}.{ext}")
cfg = yaml.safe_load(open(ROOT / "configs/swe_bench_lite_3day.yaml"))
cfg["study_id"] = "smoke-v1"
cfg["validate"] = {**cfg.get("validate", {}), "n_checkpoints": 2, "seeds_per_arm": 1}
out = Path(sys.argv[1])
yaml.safe_dump(cfg, open(out / "smoke_v1.yaml", "w"), sort_keys=False)
a2 = yaml.safe_load(open(ROOT / "configs/swe_bench_lite_3day_actor2.yaml"))
a2["study_id"] = "smoke-a2"
yaml.safe_dump(a2, open(out / "smoke_a2.yaml", "w"), sort_keys=False)
print("picked", pick)
