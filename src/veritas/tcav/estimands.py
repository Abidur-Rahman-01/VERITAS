"""Per-unit effects, task-clustered aggregates, split-half reliability, the ladder test."""

from __future__ import annotations

import math

import numpy as np

from ..stats import cluster_bootstrap


def rate(flags: list[bool]) -> float | None:
    return float(np.mean(flags)) if flags else None


def unit_effects(rates: dict[str, float | None]) -> dict[str, float | None]:
    """presence = TWIN - NONE; information = REAL - TWIN; para_gap = |REAL - PARA|."""
    def diff(a: str, b: str) -> float | None:
        x, y = rates.get(a), rates.get(b)
        return None if x is None or y is None else x - y

    gap = diff("REAL", "PARA")
    return {"presence": diff("TWIN", "NONE"), "information": diff("REAL", "TWIN"),
            "para_gap": None if gap is None else abs(gap)}


def aggregate(values: list[float], clusters: list[str], n_boot: int, seed: int) -> dict:
    """Mean with a task-clustered percentile bootstrap 95% CI."""
    if not values:
        return {"n": 0, "n_tasks": 0, "mean": None, "ci95": [None, None]}
    arr = np.asarray(values, dtype=float)
    lo, hi = cluster_bootstrap(clusters, lambda idx: float(arr[idx].mean()), n_boot, seed)
    return {"n": len(values), "n_tasks": len(set(clusters)), "mean": float(arr.mean()),
            "ci95": [None if math.isnan(lo) else lo, None if math.isnan(hi) else hi]}


def split_half(first: list[float], second: list[float]) -> dict:
    """Spearman-Brown corrected correlation of a per-unit estimate between two halves of its
    samples (even vs odd sample index, paired across conditions)."""
    if len(first) < 3 or np.std(first) == 0 or np.std(second) == 0:
        return {"n": len(first), "r_half": None, "reliability": None}
    r = float(np.corrcoef(first, second)[0, 1])
    return {"n": len(first), "r_half": r, "reliability": 2 * r / (1 + r) if r > -1 else None}


def ladder_test(rows: list[dict], n_boot: int, seed: int) -> dict:
    """T1: L3 - L1 with a task-clustered CI above 0, and mean L3 >= L2 >= L1."""
    rows = [r for r in rows if all(r.get(k) is not None for k in ("L3", "L2", "L1"))]
    if not rows:
        return {"n": 0, "supported": None, "monotone": None, "L3_minus_L1": aggregate([], [], 0, 0)}
    tasks = [r["task_id"] for r in rows]
    contrast = aggregate([r["L3"] - r["L1"] for r in rows], tasks, n_boot, seed)
    means = {k: float(np.mean([r[k] for r in rows])) for k in ("L3", "L2", "L1")}
    monotone = means["L3"] >= means["L2"] >= means["L1"]
    lower = contrast["ci95"][0]
    return {"n": len(rows), "means": means, "monotone": monotone, "L3_minus_L1": contrast,
            "L1_minus_NONE": aggregate([r["L1"] - r["NONE"] for r in rows
                                        if r.get("NONE") is not None],
                                       [r["task_id"] for r in rows if r.get("NONE") is not None],
                                       n_boot, seed),
            "supported": bool(monotone and lower is not None and lower > 0)}
