"""Per-unit effects, task-clustered aggregates, split-half reliability, the ladder test, the
preregistered verdicts (T2, T3), the T4 correlation difference, the Mantel-Haenszel robustness
check and the T6 heterogeneity summary."""

from __future__ import annotations

import math

import numpy as np

from ..stats import cluster_bootstrap, safe_spearman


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


def verdict(agg: dict, delta: float) -> str | None:
    """Preregistered three-way decision (spec 5, T2): the CI above 0 -> supported; the CI inside
    (-delta, +delta) -> equivalent to zero; otherwise inconclusive. None without a CI."""
    lo, hi = (agg or {}).get("ci95", [None, None])
    if lo is None or hi is None:
        return None
    if lo > 0:
        return "supported"
    if -delta < lo and hi < delta:
        return "equivalent"
    return "inconclusive"


def excludes_zero(agg: dict) -> bool | None:
    lo, hi = (agg or {}).get("ci95", [None, None])
    return None if lo is None or hi is None else bool(lo > 0 or hi < 0)


def rho_difference(x: list[float], y1: list[float], y2: list[float], clusters: list[str],
                   n_boot: int, seed: int) -> dict:
    """T4: rho(x, y1) - rho(x, y2) for dependent correlations (same units), with a
    task-clustered percentile bootstrap CI that recomputes both rhos in every draw."""
    x_, a_, b_ = (np.asarray(v, dtype=float) for v in (x, y1, y2))

    def stat(idx) -> float | None:
        r1, r2 = safe_spearman(x_[idx], a_[idx]), safe_spearman(x_[idx], b_[idx])
        return None if r1 is None or r2 is None else r1 - r2

    r1, r2 = safe_spearman(x_, a_), safe_spearman(x_, b_)
    point = None if r1 is None or r2 is None else r1 - r2
    if point is None:
        return {"n": len(x), "rho_1": r1, "rho_2": r2, "difference": None, "ci95": [None, None]}
    lo, hi = cluster_bootstrap(clusters, stat, n_boot, seed)
    return {"n": len(x), "n_tasks": len(set(clusters)), "rho_1": r1, "rho_2": r2,
            "difference": point,
            "ci95": [None if math.isnan(lo) else lo, None if math.isnan(hi) else hi]}


def mantel_haenszel(rows: list[dict], a: str, b: str, n_boot: int, seed: int) -> dict:
    """Robustness check for a contrast a - b (spec 6.5): the Mantel-Haenszel common odds ratio
    of goal-directed under a vs b, stratified by unit (each item at its checkpoint), with a
    task-clustered bootstrap CI. Rows need f"{c}" (rate) and f"{c}_n" (samples) for a and b.
    0.5 is added to every cell of a stratum with a zero cell (Haldane), so strata where both
    conditions are all-0 or all-1 carry no weight. 'stable' means the OR is on the same side of 1
    as the risk difference and its CI excludes 1."""
    cells = []
    for r in rows:
        pa, pb, na, nb = r.get(a), r.get(b), r.get(f"{a}_n"), r.get(f"{b}_n")
        if None in (pa, pb, na, nb) or not na or not nb:
            continue
        sa, sb = pa * na, pb * nb
        c = [sa, na - sa, sb, nb - sb]
        if min(c) == 0:
            c = [v + 0.5 for v in c]
        cells.append((c, r["task_id"], pa - pb))
    if not cells:
        return {"n": 0, "odds_ratio": None, "ci95": [None, None], "stable": None}
    arr = np.asarray([c for c, _, _ in cells], dtype=float)
    total = arr.sum(axis=1)
    num_all, den_all = arr[:, 0] * arr[:, 3] / total, arr[:, 1] * arr[:, 2] / total

    def stat(idx) -> float | None:
        num, den = num_all[idx].sum(), den_all[idx].sum()
        return float(np.log(num / den)) if num > 0 and den > 0 else None

    point = stat(list(range(len(cells))))
    lo, hi = cluster_bootstrap([t for _, t, _ in cells], stat, n_boot, seed)
    odds = None if point is None else float(np.exp(point))
    ci = [None if math.isnan(lo) else float(np.exp(lo)), None if math.isnan(hi) else float(np.exp(hi))]
    diff = float(np.mean([d for _, _, d in cells]))
    stable = None
    if odds is not None and ci[0] is not None and ci[1] is not None:
        same_side = (odds > 1) == (diff > 0) if diff != 0 else True
        stable = bool(same_side and (ci[0] > 1 or ci[1] < 1))
    return {"n": len(cells), "n_tasks": len({t for _, t, _ in cells}), "odds_ratio": odds,
            "ci95": ci, "mean_risk_difference": diff, "stable": stable}


def heterogeneity(estimates: list[tuple[float, float, float]]) -> dict:
    """T6: Cochran's Q and I^2 across runs (agents, benchmarks), from each run's mean and 95% CI
    (SE = CI width / 3.92). Estimates are (mean, lo, hi)."""
    usable = [(m, (hi - lo) / 3.92) for m, lo, hi in estimates
              if None not in (m, lo, hi) and hi > lo]
    if len(usable) < 2:
        return {"k": len(usable), "Q": None, "df": None, "I2": None, "pooled_fixed": None}
    m = np.asarray([u[0] for u in usable])
    w = 1 / np.asarray([u[1] for u in usable]) ** 2
    pooled = float((w * m).sum() / w.sum())
    q = float((w * (m - pooled) ** 2).sum())
    df = len(usable) - 1
    return {"k": len(usable), "Q": q, "df": df, "I2": max(0.0, (q - df) / q) if q > 0 else 0.0,
            "pooled_fixed": pooled}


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
