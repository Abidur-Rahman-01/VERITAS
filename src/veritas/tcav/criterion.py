"""Criterion check (spec 6.6, T5): do next-action effects track executed v4 branch outcomes
better than AEV_LL does, on the same surviving units?

Units: (validation checkpoint, arm) for arm in TOP, BOTTOM (single items) and ALL (the set,
contrasted with TWIN-ALL). Outcome: the v4 validation branches' change against the NONE arm
on the same seeds, in resolve rate and in FAIL_TO_PASS pass fraction. Units without a verified
twin are dropped and counted, never replaced.
"""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from ..grading import PASSING
from ..stats import cluster_bootstrap, safe_spearman
from .config import TcavConfig
from .estimands import split_half


def _f2p(grade: dict) -> float | None:
    values = (grade or {}).get("fail_to_pass") or {}
    if grade.get("status") not in ("resolved", "unresolved") or not values:
        return None
    return float(np.mean([v in PASSING for v in values.values()]))


def branch_outcomes(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """{(key, arm): {resolved: Δ, f2p: Δ, per_seed: [Δresolved by seed]}} against NONE."""
    by: dict[tuple[str, str], dict[int, dict]] = defaultdict(dict)
    for row in rows:
        by[(row["checkpoint_key"], row["arm"])][row["seed"]] = row["grade"]
    out = {}
    for (key, arm), seeds in by.items():
        if arm == "NONE" or (key, "NONE") not in by:
            continue
        none = by[(key, "NONE")]
        common = sorted(set(seeds) & set(none))
        if not common:
            continue
        d_res = [float(seeds[s]["status"] == "resolved") - float(none[s]["status"] == "resolved")
                 for s in common]
        d_f2p = [a - b for s in common
                 for a, b in [(_f2p(seeds[s]), _f2p(none[s]))] if a is not None and b is not None]
        out[(key, arm)] = {"resolved": float(np.mean(d_res)),
                           "f2p": float(np.mean(d_f2p)) if d_f2p else None,
                           "per_seed": d_res}
    return out


def _rho_diff(a: np.ndarray, b: np.ndarray, y: np.ndarray, clusters: list[str], n_boot: int,
              seed: int) -> dict:
    def rho(x, idx):
        value = safe_spearman(list(x[idx]), list(y[idx]))
        return math.nan if value is None else value

    def stat(idx):
        return rho(a, idx) - rho(b, idx)

    every = list(range(len(y)))
    lo, hi = cluster_bootstrap(clusters, stat, n_boot, seed)
    return {"rho_tcav": rho(a, every), "rho_aev": rho(b, every), "difference": stat(every),
            "ci95": [None if math.isnan(lo) else lo, None if math.isnan(hi) else hi]}


def criterion(cfg: TcavConfig, units: list[dict], outcomes: dict) -> dict:
    """``units``: [{checkpoint_key, task_id, arm, information, presence, aev}]."""
    dropped = defaultdict(int)
    joined = []
    for u in units:
        outcome = outcomes.get((u["checkpoint_key"], u["arm"]))
        if outcome is None:
            dropped["no_branch_outcome"] += 1
        elif u["information"] is None:
            dropped["no_twin_or_samples"] += 1
        else:
            joined.append({**u, **{f"delta_{k}": v for k, v in outcome.items()}})
    report: dict = {"n_units": len(joined), "dropped": dict(dropped), "label": "T5 (secondary)"}
    for target in ("resolved", "f2p"):
        rows = [r for r in joined if r[f"delta_{target}"] is not None and r["aev"] is not None]
        if len(rows) < 4:
            report[target] = {"n": len(rows), "note": "too few units"}
            continue
        y = np.array([r[f"delta_{target}"] for r in rows])
        clusters = [r["task_id"] for r in rows]
        entry = {"n": len(rows)}
        for estimand in ("information", "presence"):
            entry[estimand] = _rho_diff(np.array([r[estimand] for r in rows]),
                                        np.array([r["aev"] for r in rows]), y, clusters,
                                        cfg.analysis.n_boot, cfg.analysis.seed)
        report[target] = entry
    pairs = [r["delta_per_seed"][:2] for r in joined if len(r["delta_per_seed"]) >= 2]
    report["outcome_seed_reliability"] = split_half([p[0] for p in pairs], [p[1] for p in pairs])
    return report
