"""Is the 'random' AUROC of 0.69 a seed fluke or a bug? Null distribution over seeds."""
import sys
import numpy as np
from sklearn.metrics import roc_auc_score
sys.path.insert(0, "/mnt/d/2110001/VERITAS/src")
from veritas.config import load_config
from veritas.study import Study
study = Study(load_config(sys.argv[1]), backend=object())
data = study.dataset()
v = data["values"]; y = (v > study.cfg.probe.positive_threshold).astype(int)
print("n", len(y), "positives", y.sum(), "threshold", study.cfg.probe.positive_threshold)
print("values==0 exactly:", int((v == 0).sum()), " unique values:", len(np.unique(v)))
aucs = [roc_auc_score(y, np.random.default_rng(s).random(len(y))) for s in range(2000)]
print("seed0", round(aucs[0], 3), "null mean", round(np.mean(aucs), 3), "sd", round(np.std(aucs), 3),
      "share >= seed0:", np.mean(np.array(aucs) >= aucs[0]))
# Does label order follow item order (e.g. sorted by family/checkpoint)?
print("AUROC of item index:", round(roc_auc_score(y, np.arange(len(y))), 3))
