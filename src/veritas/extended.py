"""Extended analyses for the paper: noise floor, per-actor results, reliability ceiling, placebo
controls, edit-token AEV, RQ2 equivalence and sensitivity, secondary-test multiplicity.

Usage (after ``analyze``/``offline report``)::

    python -m veritas.extended --config CONFIG --actor NAME=RUN_DIR ... --scorer NAME=RUN_DIR ...

``--actor`` names another actor whose cross-labels of this run exist (``RUN_DIR/cross_labels/<this
study>/``). ``--scorer`` names a run directory holding variants of this run
(``RUN_DIR/variants/<this study>/<variant>/``); the name says whose model scored them. Outputs
``analysis/extended.json``, ``analysis/extended.md`` and ``analysis/paper/tables_ext.tex``.
Everything is computed from run artefacts; nothing is typed in by hand.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import fisher_exact

from .stats import cluster_bootstrap, holm, paired_contrast, safe_spearman
from .util import atomic_write_json, read_json

TAUS = (0.0, 0.005, 0.01, 0.02, 0.05, 0.1)
N_BOOT = 2000
EQUIVALENCE_MARGIN = 0.3  # the pre-registered H2 threshold, used as the equivalence margin


def _task(key: str) -> str:
    return key.rsplit("__", 2)[0]


def _ci(clusters, stat, level=0.95):
    lo, hi = cluster_bootstrap(clusters, stat, N_BOOT, 0, level)
    return None if math.isnan(lo) else [lo, hi]


def _r(x):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else float(x)


# --- measurements: (checkpoint, evidence_id) -> value -------------------------------------------
class Table:
    """All per-item measurements, keyed by (checkpoint_key, evidence_id)."""

    def __init__(self, run: Path):
        self.run = run
        self.study_id = read_json(run / "config.json")["config"]["study_id"]
        split = read_json(run / "split.json")["tasks"]
        self.keep = lambda key: split.get(_task(key)) in ("train", "dev")
        self.repo = {}
        for line in (run / "tasks.jsonl").read_text().splitlines():
            row = json.loads(line)
            self.repo[row["instance_id"]] = row["repo"]
        self.values: dict[str, dict[tuple[str, str], float]] = {}
        self.family: dict[tuple[str, str], str] = {}
        self.focus: dict[str, dict[tuple[str, str], float]] = {}

    def _put(self, name, key, eid, value):
        if value is not None and math.isfinite(value) and self.keep(key):
            self.values.setdefault(name, {})[(key, eid)] = float(value)

    def load_labels(self, name: str, folder: Path) -> int:
        n = 0
        for path in sorted(folder.glob("*.json")) if folder.exists() else []:
            label = read_json(path)
            for row in label.get("items", []):
                self.family[(path.stem, row["evidence_id"])] = row["family"]
                self._put(name, path.stem, row["evidence_id"], row.get("aev_single"))
                for fname, fval in (row.get("aev_single_focus") or {}).items():
                    self._put(f"{name}:edit_{fname}", path.stem, row["evidence_id"], fval)
                n += 1
        return n

    def load_variant(self, name: str, folder: Path) -> dict:
        excluded = total = 0
        for path in sorted(folder.glob("*.json")) if folder.exists() else []:
            result = read_json(path)
            for row in result.get("items", []):
                total += 1
                if row.get("excluded"):
                    excluded += 1
                    continue
                self._put(name, path.stem, row["evidence_id"], row.get("aev_single"))
        return {"items": total, "excluded": excluded}

    def pairs(self, a: str, b: str, only=None):
        va, vb = self.values.get(a, {}), self.values.get(b, {})
        keys = sorted(set(va) & set(vb) & set(only)) if only is not None else sorted(
            set(va) & set(vb))
        return keys, np.asarray([va[k] for k in keys]), np.asarray([vb[k] for k in keys])

    def clusters(self, keys, level="task"):
        if level == "repo":
            return [self.repo.get(_task(k[0]), _task(k[0])) for k in keys]
        return [_task(k[0]) for k in keys]


# --- statistics ---------------------------------------------------------------------------------
def distribution(t: Table, name: str) -> dict | None:
    vals = t.values.get(name)
    if not vals:
        return None
    keys = sorted(vals)
    x = np.asarray([vals[k] for k in keys])
    cl = t.clusters(keys, "repo")
    cl_task = t.clusters(keys, "task")
    rows = []
    for tau in TAUS:
        harm = lambda idx, tau=tau: float(np.mean(x[idx] < -tau)) if tau else float(  # noqa: E731
            np.mean(x[idx] <= 0))
        help_ = lambda idx, tau=tau: float(np.mean(x[idx] > tau))  # noqa: E731

        def ratio(idx, tau=tau):
            h, p = harm(idx), help_(idx)
            return h / p if p > 0 else None
        idx = list(range(len(x)))
        rows.append({"tau": tau, "harm": harm(idx), "harm_ci95": _ci(cl, harm),
                     # C9 (fix plan): task-clustered CIs next to the repository-clustered ones
                     "harm_ci95_task": _ci(cl_task, harm), "help_ci95_task": _ci(cl_task, help_),
                     "help": help_(idx), "help_ci95": _ci(cl, help_),
                     "neutral": 1 - harm(idx) - help_(idx), "ratio": ratio(idx),
                     "ratio_ci95": _ci(cl, ratio)})
    return {"n": len(x), "mean": float(x.mean()), "median": float(np.median(x)),
            "q25": float(np.percentile(x, 25)), "q75": float(np.percentile(x, 75)),
            "sd": float(x.std(ddof=1)) if len(x) > 1 else None, "thresholds": rows}


def agreement(t: Table, a: str, b: str, only=None) -> dict | None:
    keys, x, y = t.pairs(a, b, only)
    if len(keys) < 3:
        return None
    cl = t.clusters(keys)
    rho = safe_spearman(x, y)
    d = y - x
    return {
        "a": a, "b": b, "n": len(keys), "spearman": rho,
        "spearman_ci95": _ci(cl, lambda i: safe_spearman(x[i], y[i])),
        "pearson": float(np.corrcoef(x, y)[0, 1]) if np.ptp(x) and np.ptp(y) else None,
        "sign_agreement": float(np.mean((x > 0) == (y > 0))),
        "sign_agreement_ci95": _ci(cl, lambda i: float(np.mean((x[i] > 0) == (y[i] > 0)))),
        "harm_a": float(np.mean(x <= 0)), "harm_b": float(np.mean(y <= 0)),
        "mean_diff": float(d.mean()), "sd_diff": float(d.std(ddof=1)),
        # measurement noise if a and b are two noisy readings of one quantity
        "noise_sd": float(d.std(ddof=1) / math.sqrt(2)),
    }


def placebo(t: Table, real: str, fake: str, only=None) -> dict | None:
    keys, x, y = t.pairs(real, fake, only)
    if len(keys) < 3:
        return None
    cl = t.clusters(keys)
    diff = x - y

    def mean_diff(i):
        return float(np.mean(diff[i]))
    return {
        "real": real, "placebo": fake, "n": len(keys),
        "harm_real": float(np.mean(x <= 0)), "harm_placebo": float(np.mean(y <= 0)),
        "harm_placebo_ci95": _ci(t.clusters(keys, "repo"), lambda i: float(np.mean(y[i] <= 0))),
        "mean_real": float(x.mean()), "mean_placebo": float(y.mean()),
        "mean_abs_real": float(np.abs(x).mean()), "mean_abs_placebo": float(np.abs(y).mean()),
        "spearman_real_placebo": safe_spearman(x, y),
        "spearman_ci95": _ci(cl, lambda i: safe_spearman(x[i], y[i])),
        "content_effect_mean": mean_diff(list(range(len(x)))),
        "content_effect_ci95": _ci(cl, mean_diff),
        "share_real_above_placebo": float(np.mean(diff > 0)),
    }


def rq2_extended(run: Path, t: Table, value_names: dict[str, str]) -> dict:
    """Bounded-null reading of H2: 90% CI (TOST at the pre-registered margin), non-zero deltas,
    budget-cap sensitivity, stratification by whether the agent had already edited, and the
    same test with edit-token AEV."""
    from .analysis import rq2

    repos = t.repo
    base = rq2(run, repos, 200)
    points = base.get("points", [])
    if not points:
        return {}
    rows = [json.loads(line) for line in (run / "validate.jsonl").read_text().splitlines()
            if line.strip()]
    capped = defaultdict(int)
    count = defaultdict(int)
    for r in rows:
        count[(r["checkpoint_key"], r["arm"])] += 1
        capped[(r["checkpoint_key"], r["arm"])] += r.get("termination") == "credit_cap"
    plan = {c["key"]: c for c in read_json(run / "validate_plan.json")}
    from .refset import source_paths

    gold = {}
    for line in (run / "tasks.jsonl").read_text().splitlines():
        row = json.loads(line)
        gold[row["instance_id"]] = set(source_paths(row.get("gold_patch") or row.get("patch", "")))
    on_gold = {}
    for k in plan:
        touched = set(source_paths(read_json(run / "checkpoints" / f"{k}.json")["diff"]))
        on_gold[k] = bool(touched & gold.get(_task(k), set()))

    def test(sel, x_of=lambda p: p["aev_ll"], y="d_resolved"):
        pts = [p for p in points if sel(p) and p.get(y) is not None and x_of(p) is not None]
        if len(pts) < 5:
            return {"n": len(pts), "spearman": None}
        x = np.asarray([x_of(p) for p in pts])
        yv = np.asarray([p[y] for p in pts])
        cl = [_task(p["checkpoint"]) for p in pts]
        stat = lambda i: safe_spearman(x[i], yv[i])  # noqa: E731
        ci90 = _ci(cl, stat, 0.90)
        return {"n": len(pts), "spearman": safe_spearman(x, yv), "ci95": _ci(cl, stat),
                "ci90": ci90,
                "equivalent_within_margin": bool(ci90 and -EQUIVALENCE_MARGIN < ci90[0]
                                                 and ci90[1] < EQUIVALENCE_MARGIN),
                "share_zero": float(np.mean(yv == 0))}

    def no_cap(p):
        k, arm = p["checkpoint"], p["arm"]
        return capped[(k, arm)] == 0 and capped[(k, "NONE")] == 0

    out = {
        "primary": test(lambda p: True),
        "f2p": test(lambda p: True, y="d_f2p"),
        "nonzero_delta": test(lambda p: p["d_resolved"] != 0),
        "no_credit_cap": test(no_cap),
        "no_credit_cap_f2p": test(no_cap, y="d_f2p"),
        "edit_touches_gold_file": test(lambda p: on_gold.get(p["checkpoint"], False)),
        "edit_misses_gold_files": test(lambda p: not on_gold.get(p["checkpoint"], False)),
        "equivalence_margin": EQUIVALENCE_MARGIN,
    }

    # edit-token AEV for the delivered evidence: TOP/BOTTOM single items, ALL = full set
    for label, name in value_names.items():
        vals = t.values.get(name, {})

        def x_edit(p, vals=vals):
            cand = plan[p["checkpoint"]]
            if p["arm"] in ("TOP", "BOTTOM"):
                eid = cand["top" if p["arm"] == "TOP" else "bottom"]["evidence_id"]
                return vals.get((p["checkpoint"], eid))
            return None  # ALL needs the full-set edit value; not item-level
        out[f"edit:{label}"] = test(lambda p: p["arm"] in ("TOP", "BOTTOM"), x_of=x_edit)
        out[f"edit:{label}:f2p"] = test(lambda p: p["arm"] in ("TOP", "BOTTOM"), x_of=x_edit,
                                        y="d_f2p")
    out["standard_top_bottom_only"] = test(lambda p: p["arm"] in ("TOP", "BOTTOM"))
    return out


def secondary_tests(run: Path, t: Table, name: str) -> dict:
    """Exploratory RQ1 contrasts with Holm correction across the family of secondary tests."""
    vals = t.values.get(name, {})
    tests = {}
    bsg = {}
    for path in sorted((run / "bsg").glob("*.json")) if (run / "bsg").exists() else []:
        bsg.update(read_json(path))
    cells = np.zeros((2, 2), dtype=int)
    for (key, eid), v in vals.items():
        if bsg.get(eid) is not None:
            cells[0 if bsg[eid] else 1, 0 if v > 0 else 1] += 1
    if cells.sum():
        tests["bug_discriminative_x_valuable"] = {
            "table": cells.tolist(), "p": float(fisher_exact(cells)[1])}
    obs = np.zeros((2, 2), dtype=int)
    for (key, eid), v in vals.items():
        fam = t.family.get((key, eid), "")
        obs[0 if fam in ("F1", "F2", "F3", "F4") else 1, 0 if v <= 0 else 1] += 1
    if obs.sum():
        tests["observed_vs_opinion_harm"] = {"table": obs.tolist(),
                                             "p": float(fisher_exact(obs)[1])}
    mem_path = run / "memorization.jsonl"
    if mem_path.exists():
        mem = {}
        for line in mem_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                mem[r["task_id"]] = r["lp_without_issue"]
        median = float(np.median(list(mem.values())))
        m = np.zeros((2, 2), dtype=int)
        for (key, eid), v in vals.items():
            lp = mem.get(_task(key))
            if lp is not None:
                m[0 if lp <= median else 1, 0 if v <= 0 else 1] += 1
        if m.sum():
            tests["low_vs_high_memorization_harm"] = {"table": m.tolist(),
                                                      "p": float(fisher_exact(m)[1])}
    adjusted = holm({k: v["p"] for k, v in tests.items()})
    for k in tests:
        tests[k]["p_holm"] = adjusted[k]
    return tests


def learning_curve(cfg, fractions=(0.25, 0.5, 0.75, 1.0), seeds=(0, 1, 2)) -> list[dict]:
    """Probe AUROC as a function of the number of training tasks (task-grouped CV)."""
    from .probe import cross_validate
    from .study import Study

    study = Study(cfg, backend=_NoBackend())
    data = study.dataset()
    tasks = sorted(set(data["tasks"]))
    rows = []
    for fs in ("full", "no_hidden"):
        for frac in fractions:
            aucs = []
            for seed in seeds:
                rng = np.random.default_rng(seed)
                keep = set(rng.choice(tasks, size=max(4, int(round(frac * len(tasks)))),
                                      replace=False))
                idx = [i for i, task in enumerate(data["tasks"]) if task in keep]
                try:
                    res = cross_validate([data["records"][i] for i in idx],
                                         np.asarray(data["values"])[idx],
                                         [data["tasks"][i] for i in idx],
                                         [data["checkpoints"][i] for i in idx], "logistic", fs,
                                         cfg.probe.folds, cfg.probe.positive_threshold, seed)
                    aucs.append(res.metrics["auroc"])
                except ValueError:
                    continue
            rows.append({"features": fs, "fraction": frac, "n_tasks": int(round(frac * len(tasks))),
                         "auroc_mean": float(np.mean(aucs)) if aucs else None,
                         "auroc_sd": float(np.std(aucs)) if len(aucs) > 1 else None})
    return rows


class _NoBackend:
    name = "none"

    def __getattr__(self, item):
        raise RuntimeError("the extended analysis must not call the model")


# --- fix plan §5 and §13: post hoc analyses, specified before computation ----------------------
# docs/PREREG_ADDENDUM_2026-12-05.md fixes every estimand, test and reading below.
OBSERVED = ("F1", "F2", "F3", "F4")


def rin(x) -> np.ndarray:
    """Rank-based inverse-normal scores, Phi^-1((rank - 0.5) / n) (average ranks for ties)."""
    from scipy.stats import norm, rankdata

    x = np.asarray(x, dtype=float)
    return norm.ppf((rankdata(x) - 0.5) / len(x)) if len(x) else x


def _ci_dict(clusters, stat, level=0.95) -> dict:
    """Percentile CIs for every key of a dict-valued statistic, all from the same task-cluster
    resamples (seed 0, N_BOOT draws), as ``stats.cluster_bootstrap`` draws them."""
    groups: dict[str, list[int]] = defaultdict(list)
    for i, c in enumerate(clusters):
        groups[c].append(i)
    keys = sorted(groups)
    rng = np.random.default_rng(0)
    draws: dict[str, list[float]] = defaultdict(list)
    for _ in range(N_BOOT):
        picked = rng.choice(len(keys), size=len(keys), replace=True)
        value = stat([i for k in picked for i in groups[keys[k]]]) or {}
        for name, v in value.items():
            if v is not None and np.isfinite(v):
                draws[name].append(v)
    lo, hi = (1 - level) / 2 * 100, (1 + level) / 2 * 100
    return {name: [float(np.percentile(d, lo)), float(np.percentile(d, hi))]
            for name, d in draws.items() if d}


def _cov(a, b) -> float:
    return float(np.cov(a, b, ddof=1)[0, 1])


def _keys_where(t: Table, family_filter) -> set | None:
    if family_filter is None:
        return None
    return {k for k, f in t.family.items() if family_filter(f)}


def _common(t: Table, names: list[str], only=None) -> list:
    if any(n not in t.values for n in names):
        return []
    keys = set.intersection(*(set(t.values[n]) for n in names))
    if only is not None:
        keys &= set(only)
    return sorted(keys)


def c1_decomposition(t: Table, prefix: str = "actor1", base: str = "actor1",
                     scale: str = "rin", only=None) -> dict | None:
    """C1 as first planned (superseded by N1, which separates content from card format):
    checkpoint = Cov(X, placebo), content = Cov(X, para) - Cov(X, placebo), format sensitivity =
    Cov(X, para) - Cov(X, format), residual = Var(X) - Cov(X, para); shares of Var(X)."""
    names = [base, f"{prefix}:paraphrase", f"{prefix}:placebo_crosstask", f"{prefix}:format"]
    keys = _common(t, names, only)
    if len(keys) < 10:
        return None
    m = np.column_stack([[t.values[n][k] for k in keys] for n in names])
    if scale == "rin":
        m = np.column_stack([rin(m[:, j]) for j in range(m.shape[1])])
    cl = t.clusters(keys)

    def comp(idx, which):
        x, para, pl, fmt = (m[idx, j] for j in range(4))
        v = float(np.var(x, ddof=1))
        if v <= 0:
            return None
        c_para, c_pl, c_fmt = _cov(x, para), _cov(x, pl), _cov(x, fmt)
        return {"checkpoint": c_pl, "content": c_para - c_pl, "format": c_para - c_fmt,
                "residual": v - c_para}[which] / v
    out = {"n": len(keys), "scale": scale}
    allidx = list(range(len(keys)))
    parts = ("checkpoint", "content", "format", "residual")
    for which in parts:
        out[which] = comp(allidx, which)
    cis = _ci_dict(cl, lambda i: {w: comp(i, w) for w in parts})
    for which in parts:
        out[f"{which}_ci95"] = cis.get(which)
    return out


N1_NAMES = ("X_A", "X_B", "para_A", "P_A", "P_B", "P2_A")


def n1_components(t: Table, prefix: str = "actor1", base: str = "actor1", scale: str = "rin",
                  only=None) -> dict | None:
    """N1: placebo x format generalizability study (variance components as shares of Var(X_A))."""
    names = [base, f"{prefix}:format", f"{prefix}:paraphrase", f"{prefix}:placebo_crosstask",
             f"{prefix}:placebo_crosstask_format", f"{prefix}:placebo_crosstask_2"]
    keys = _common(t, names, only)
    if len(keys) < 10:
        return None
    m = np.column_stack([[t.values[n][k] for k in keys] for n in names])
    if scale == "rin":
        m = np.column_stack([rin(m[:, j]) for j in range(m.shape[1])])
    cl = t.clusters(keys)

    def stats(idx) -> dict | None:
        xa, xb, para, pa, pb, p2 = (m[idx, j] for j in range(6))
        v = float(np.var(xa, ddof=1))
        if v <= 0 or np.ptp(pa) == 0 or np.ptp(p2) == 0:
            return None
        r, r_b = _cov(xa, pa) / v, _cov(xa, pb) / v
        s = (_cov(xa, xb) - _cov(xa, pb)) / v
        f = (_cov(xa, para) - _cov(xa, pa)) / v - s
        e = (v - _cov(xa, para)) / v
        r_p = float(np.corrcoef(pa, p2)[0, 1])
        rho_xp = float(np.corrcoef(xa, pa)[0, 1])
        out = {"R": r, "R_format": r_b, "S": s, "F": f, "noise": e, "r_placebo": r_p,
               "rho_x_placebo": rho_xp}
        for label, rx in (("paraphrase", float(np.corrcoef(xa, para)[0, 1])),
                          ("format", float(np.corrcoef(xa, xb)[0, 1]))):
            out[f"r_x_{label}"] = rx
            out[f"r_D_{label}"] = ((0.5 * (rx + r_p) - rho_xp) / (1 - rho_xp)
                                   if rho_xp < 1 else None)
        return out
    point = stats(list(range(len(keys))))
    if point is None:
        return None
    res = {"n": len(keys), "scale": scale, **point}
    cis = _ci_dict(cl, stats)
    for k in point:
        res[f"{k}_ci95"] = cis.get(k)
    lo, hi = res["S_ci95"] or (None, None)
    if lo is None:
        reading = None
    elif lo <= 0 and hi < 0.10:
        reading = "a"  # no format-invariant content
    elif lo <= 0:
        reading = "b"  # not distinguishable from zero; up to the upper bound not excluded
    elif res["S"] < res["R"]:
        reading = "c"  # checkpoint-dominated with a small but real content signal
    else:
        reading = "d"  # content large
    res["reading"] = reading
    return res


def h1b_noise_null(run: Path, t: Table, order_dir: Path, n_null: int = N_BOOT,
                   seed: int = 0) -> dict | None:
    """C2: is 'the best subset is a proper non-empty subset' more common than noise alone makes
    it? Exchangeable null with set-level noise from the reversed-order variant."""
    orig, order = {}, {}
    rows_by_ckpt = {}
    for path in sorted((run / "labels").glob("*.json")):
        if not t.keep(path.stem):
            continue
        label = read_json(path)
        fams = label.get("families") or []
        subsets = {tuple(r["key"]): r["aev_ll"] for r in label["rows"]
                   if r["kind"] == "family_subset"}
        if label.get("summary") and len(fams) >= 2 and all(v is not None
                                                           for v in subsets.values()):
            rows_by_ckpt[path.stem] = (fams, subsets, label["summary"]["best_subset"])
        for key, v in subsets.items():
            if key and v is not None:
                orig[(path.stem, key)] = v
    for path in sorted(order_dir.glob("*.json")) if order_dir.exists() else []:
        for r in read_json(path).get("rows", []):
            if r["kind"] == "family_subset" and r["key"] and r["aev_ll"] is not None:
                order[(path.stem, tuple(r["key"]))] = r["aev_ll"]
    both = sorted(set(orig) & set(order))
    if len(both) < 10 or not rows_by_ckpt:
        return None
    sigma = float(np.std([order[k] - orig[k] for k in both], ddof=1) / math.sqrt(2))
    keys = sorted(rows_by_ckpt)
    kinds = []
    for k in keys:
        fams, _, best = rows_by_ckpt[k]
        kinds.append("empty" if not best else ("all" if len(best) == len(fams) else "proper"))
    observed = float(np.mean([k == "proper" for k in kinds]))
    rng = np.random.default_rng(seed)
    null = []
    shapes = []
    for k in keys:
        fams, subsets, _ = rows_by_ckpt[k]
        nonempty = [s for s in subsets if s]
        full_idx = nonempty.index(tuple(sorted(fams)))
        shapes.append((float(np.mean([subsets[s] for s in nonempty])), len(nonempty), full_idx))
    for _ in range(n_null):
        proper = 0
        for mean, n_ne, full_idx in shapes:
            vals = mean + rng.normal(0.0, sigma, n_ne)
            best = int(np.argmax(vals))
            if vals[best] > 0 and best != full_idx:  # empty (0) wins when every value <= 0
                proper += 1
        null.append(proper / len(shapes))
    null = np.asarray(null)
    margin = 1.96 * math.sqrt(2) * sigma
    aware = []
    for k in keys:
        fams, subsets, _ = rows_by_ckpt[k]
        full = subsets[tuple(sorted(fams))]
        proper_vals = [v for s, v in subsets.items() if s and len(s) < len(fams)]
        aware.append(bool(proper_vals) and max(proper_vals) - full > margin)
    aware = np.asarray(aware, dtype=float)
    cl_task = [_task(k) for k in keys]
    cl_repo = [t.repo.get(_task(k), _task(k)) for k in keys]
    share = lambda i: float(np.mean(aware[i]))  # noqa: E731
    q975 = float(np.percentile(null, 97.5))
    aware_ci = _ci(cl_task, share)
    return {"n_checkpoints": len(keys), "sigma_set": sigma, "n_subset_pairs": len(both),
            "observed": observed, "null_mean": float(null.mean()),
            "null_q025": float(np.percentile(null, 2.5)), "null_q975": q975,
            "p_null_ge_observed": float(np.mean(null >= observed)),
            "noise_aware_margin": margin, "noise_aware_share": float(aware.mean()),
            "noise_aware_ci95": aware_ci, "noise_aware_ci95_repo": _ci(cl_repo, share),
            "holds_beyond_noise": bool(observed > q975 or (aware_ci and aware_ci[0] > 0))}


def _value_row(label: dict, eid: str) -> dict | None:
    """The scored condition behind an item's single value (item_single, or the full set when
    the checkpoint holds one item)."""
    rows = label.get("rows", [])
    single = next((r for r in rows if r["kind"] == "item_single" and r["key"] == [eid]), None)
    if single is not None:
        return single
    if len(label.get("items", [])) == 1:
        return next((r for r in rows if r["kind"] == "family_subset"
                     and r["key"] == label.get("families")), None)
    return None


def gold_only_harm(run: Path, keep=None) -> dict | None:
    """C3: harm under the gold reference alone (sign exact from stored log-probs), next to the
    harm under the all-passing maximum of Eq. (1), on the same items; v4 items split by whether
    the checkpoint's own rollout resolved."""
    own = {}
    if (run / "collect.jsonl").exists():
        for line in (run / "collect.jsonl").read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                own[(r["task_id"], str(r["seed"]))] = r["grade"]["status"] == "resolved"
    split = read_json(run / "split.json")["tasks"]
    rows = []
    for path in sorted((run / "labels").glob("*.json")):
        task = _task(path.stem)
        if split.get(task) not in ("train", "dev") or (keep and not keep(path.stem)):
            continue
        label = read_json(path)
        neutral = next((r for r in label.get("rows", []) if r["kind"] == "family_subset"
                        and not r["key"]), None)
        if neutral is None:
            continue
        for item in label.get("items", []):
            if item.get("aev_single") is None:
                continue
            row = _value_row(label, item["evidence_id"])
            a = (row or {}).get("logprobs", {}).get("gold")
            b = neutral.get("logprobs", {}).get("gold")
            if a is None or b is None:
                continue
            seed = path.stem.rsplit("__", 2)[1]
            rows.append({"task": task, "harm_gold": a - b <= 0,
                         "harm_all": item["aev_single"] <= 0,
                         "n_refs": len(label.get("references", [])),
                         "own_resolved": own.get((task, seed))})
    if not rows:
        return None
    cl = [r["task"] for r in rows]
    hg = np.asarray([r["harm_gold"] for r in rows], dtype=float)
    ha = np.asarray([r["harm_all"] for r in rows], dtype=float)

    def block(sel):
        idx = [i for i, r in enumerate(rows) if sel(r)]
        if not idx:
            return None
        c = [cl[i] for i in idx]
        g, a = hg[idx], ha[idx]
        return {"n": len(idx), "harm_gold": float(g.mean()),
                "harm_gold_ci95": _ci(c, lambda i: float(g[i].mean())),
                "harm_all_passing": float(a.mean()),
                "harm_all_passing_ci95": _ci(c, lambda i: float(a[i].mean())),
                "share_multi_reference": float(np.mean([rows[i]["n_refs"] > 1 for i in idx]))}
    return {"all": block(lambda r: True),
            "own_rollout_resolved": block(lambda r: r["own_resolved"] is True),
            "own_rollout_unresolved": block(lambda r: r["own_resolved"] is False)}


def outcome_reliability(run: Path, r_x: dict[str, float | None]) -> dict | None:
    """C4: split-half (seed) reliability of the branch outcome deltas, Spearman-Brown, and the
    attenuation ceiling sqrt(r_x r_y) for a perfectly valid label."""
    from .analysis import _f2p_fraction

    path = run / "validate.jsonl"
    if not path.exists():
        return None
    res, f2p = {}, {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["grade"]["status"] not in ("resolved", "unresolved"):
            continue
        k = (r["checkpoint_key"], r["arm"], r["seed"])
        res[k] = int(r["grade"]["status"] == "resolved")
        frac = _f2p_fraction(r["grade"])
        if frac is not None:
            f2p[k] = frac
    seeds = sorted({k[2] for k in res})
    if len(seeds) < 2:
        return None
    s1, s2 = seeds[0], seeds[1]
    out = {"seeds": [s1, s2]}
    for name, table in (("resolved", res), ("f2p", f2p)):
        pts = []
        for (ckpt, arm, seed) in table:
            if arm == "NONE" or seed != s1:
                continue
            need = [(ckpt, arm, s1), (ckpt, "NONE", s1), (ckpt, arm, s2), (ckpt, "NONE", s2)]
            if all(n in table for n in need):
                pts.append((_task(ckpt), table[need[0]] - table[need[1]],
                            table[need[2]] - table[need[3]]))
        pts.sort()
        if len(pts) < 5:
            out[name] = {"n": len(pts)}
            continue
        a = np.asarray([p[1] for p in pts], dtype=float)
        b = np.asarray([p[2] for p in pts], dtype=float)
        cl = [p[0] for p in pts]

        def half(i, a=a, b=b):
            if np.ptp(a[i]) == 0 or np.ptp(b[i]) == 0:
                return None
            return float(np.corrcoef(a[i], b[i])[0, 1])
        r = half(list(range(len(pts))))
        r_y = None if r is None else (2 * r / (1 + r) if r > 0 else 0.0)
        block = {"n": len(pts), "split_half_r": r, "split_half_r_ci95": _ci(cl, half),
                 "share_zero_seed1": float(np.mean(a == 0)),
                 "share_zero_seed2": float(np.mean(b == 0)), "r_y": r_y}
        for label, rx in r_x.items():
            if rx is not None and r_y is not None and rx > 0:
                ceiling = math.sqrt(rx * r_y)
                block[f"ceiling_{label}"] = ceiling
        out[name] = block
    return out


def cross_actor_common(t: Table, base_of: dict[str, str], rel: dict[str, float | None]) -> dict:
    """C5: pairwise agreement restricted to the items every actor scored."""
    names = [n for n in ("actor1", "actor2", "actor3") if n in base_of
             and base_of[n] in t.values]
    if len(names) < 3:
        return {}
    keys = set.intersection(*(set(t.values[base_of[n]]) for n in names))
    out = {"n": len(keys), "pairs": {}}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            out["pairs"][f"{a}~{b}"] = agreement(t, base_of[a], base_of[b], keys)
    res = out["pairs"].get("actor1~actor3")
    out["disattenuated"] = {}
    for label, (ra, rb) in rel.items():
        if res and res["spearman"] is not None and ra and rb and ra > 0 and rb > 0:
            out["disattenuated"][f"actor1~actor3:{label}"] = res["spearman"] / math.sqrt(ra * rb)
    return out


def observed_slice(t: Table) -> dict:
    """C6: headline results for observed (F1-F4) vs model-written (F5, F6) items."""
    out = {}
    for name, pred in (("observed", lambda f: f in OBSERVED),
                       ("model_written", lambda f: f not in OBSERVED)):
        only = _keys_where(t, pred)
        vals = {k: v for k, v in t.values.get("actor1", {}).items() if k in only}
        keys = sorted(vals)
        x = np.asarray([vals[k] for k in keys])
        block = {"n": len(keys)}
        if len(keys):
            cl = t.clusters(keys)
            block["harm"] = float(np.mean(x <= 0))
            block["harm_ci95"] = _ci(cl, lambda i, x=x: float(np.mean(x[i] <= 0)))
        block["placebo_crosstask"] = placebo(t, "actor1", "actor1:placebo_crosstask", only)
        block["format_reliability"] = agreement(t, "actor1", "actor1:format", only)
        block["paraphrase_reliability"] = agreement(t, "actor1", "actor1:paraphrase", only)
        block["actor1~actor3"] = agreement(t, "actor1", "actor3", only)
        out[name] = block
    total = len(t.values.get("actor1", {}))
    out["share_model_written"] = (out["model_written"]["n"] / total) if total else None
    return out


def _rq2_points(run: Path, t: Table) -> list[dict]:
    from .analysis import rq2

    return rq2(run, t.repo, 200).get("points", [])


def receptiveness_vs_outcome(run: Path, t: Table, points: list[dict]) -> dict | None:
    """C7 (exploratory): mean placebo value at a validated checkpoint vs its ALL - NONE delta."""
    by_ckpt = defaultdict(list)
    for name in ("actor1:placebo_crosstask", "actor1:placebo_length"):
        for (key, _), v in t.values.get(name, {}).items():
            by_ckpt[key].append(v)
    pts = [p for p in points if p["arm"] == "ALL" and by_ckpt.get(p["checkpoint"])]
    if len(pts) < 5:
        return None
    r_c = np.asarray([np.mean(by_ckpt[p["checkpoint"]]) for p in pts])
    cl = [_task(p["checkpoint"]) for p in pts]
    out = {"n": len(pts)}
    for y in ("d_resolved", "d_f2p"):
        sel = [i for i, p in enumerate(pts) if p.get(y) is not None]
        yv = np.asarray([pts[i][y] for i in sel])
        xv = r_c[sel]
        c = [cl[i] for i in sel]
        out[y] = {"n": len(sel), "spearman": safe_spearman(xv, yv),
                  "ci95": _ci(c, lambda i, xv=xv, yv=yv: safe_spearman(xv[i], yv[i]))}
    return out


def checkpoint_stage(run: Path, t: Table) -> dict | None:
    """C8: share of checkpoints whose diff touches a gold-patch file; harm and placebo by stage."""
    from .refset import source_paths

    gold = {}
    for line in (run / "tasks.jsonl").read_text().splitlines():
        row = json.loads(line)
        gold[row["instance_id"]] = set(source_paths(row.get("gold_patch") or row.get("patch", "")))
    stage = {}
    keys = sorted({k for k, _ in t.values.get("actor1", {})})
    for key in keys:
        path = run / "checkpoints" / f"{key}.json"
        if path.exists():
            touched = set(source_paths(read_json(path)["diff"]))
            stage[key] = bool(touched & gold.get(_task(key), set()))
    if not stage:
        return None
    out = {"n_checkpoints": len(stage), "share_on_gold": float(np.mean(list(stage.values())))}
    for name, flag in (("on_gold", True), ("not_on_gold", False)):
        only = {k for k in t.values.get("actor1", {}) if stage.get(k[0]) is flag}
        x = np.asarray([t.values["actor1"][k] for k in sorted(only)])
        block = {"n_checkpoints": sum(v is flag for v in stage.values()), "n_items": len(x),
                 "harm": float(np.mean(x <= 0)) if len(x) else None}
        pl = placebo(t, "actor1", "actor1:placebo_crosstask", only)
        block["placebo_spearman"] = pl["spearman_real_placebo"] if pl else None
        block["placebo_spearman_ci95"] = pl["spearman_ci95"] if pl else None
        out[name] = block
    return out


def load_ladder(folder: Path, keep) -> dict[str, dict]:
    out = {}
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        if keep(path.stem):
            out[path.stem] = read_json(path)
    return out


def ladder_tests(ladder: dict[str, dict], tau_star: float | None, value: str = "aev_ll",
                 placebo_vals: dict | None = None) -> dict | None:
    """N2: K1 (L3 > L0), K2 (L3 >= L2 >= L1), K3 (share of the attainable content signal real
    F5 items carry), paired by checkpoint, task-clustered CIs."""
    rows = []
    for key, res in sorted(ladder.items()):
        lv = {r["key"]: r.get(value) for r in res.get("rows", []) if r["kind"] == "ladder"}
        real = [r.get(value) for r in res.get("rows", []) if r["kind"] == "real_f5"
                and r.get(value) is not None]
        rows.append({"key": key, **{lvl: lv.get(lvl) for lvl in ("L0", "L1", "L2", "L3")},
                     "real": float(np.mean(real)) if real else None})
    if not rows:
        return None

    def paired(a, b):
        sel = [r for r in rows if r[a] is not None and r[b] is not None]
        d = np.asarray([r[a] - r[b] for r in sel])
        cl = [_task(r["key"]) for r in sel]
        if len(d) < 3:
            return {"n": len(d), "mean": None}
        return {"n": len(d), "mean": float(d.mean()),
                "ci95": _ci(cl, lambda i, d=d: float(d[i].mean())),
                "share_positive": float(np.mean(d > 0))}
    out = {"value": value, "n_checkpoints": len(rows), "levels": {}}
    for lvl in ("L0", "L1", "L2", "L3", "real"):
        v = np.asarray([r[lvl] for r in rows if r[lvl] is not None])
        out["levels"][lvl] = {"n": len(v), "mean": float(v.mean()) if len(v) else None,
                              "median": float(np.median(v)) if len(v) else None,
                              "share_positive": float(np.mean(v > 0)) if len(v) else None}
    k1 = paired("L3", "L0")
    if tau_star and k1.get("mean") is not None:
        k1["mean_in_tau_star"] = k1["mean"] / tau_star
    out["K1"] = k1
    slope = paired("L3", "L1")  # OLS slope on levels 1,2,3 is (L3 - L1)/2
    if slope.get("mean") is not None:
        slope = {**slope, "mean": slope["mean"] / 2,
                 "ci95": [c / 2 for c in slope["ci95"]] if slope.get("ci95") else None}
    adj32, adj21 = paired("L3", "L2"), paired("L2", "L1")
    below = lambda c: bool(c and c.get("ci95") and c["ci95"][1] < 0)  # noqa: E731
    out["K2"] = {"slope": slope, "L3_minus_L2": adj32, "L2_minus_L1": adj21,
                 "holds": bool(slope.get("ci95") and slope["ci95"][0] > 0
                               and not below(adj32) and not below(adj21))}
    sel = [r for r in rows if None not in (r["real"], r["L0"], r["L3"])]
    if len(sel) >= 3:
        real = np.asarray([r["real"] for r in sel])
        l0 = np.asarray([r["L0"] for r in sel])
        l3 = np.asarray([r["L3"] for r in sel])

        def k3(i):
            den = float(np.mean(l3[i]) - np.mean(l0[i]))
            return None if abs(den) < 1e-12 else float((np.mean(real[i]) - np.mean(l0[i])) / den)
        out["K3"] = {"n": len(sel), "ratio": k3(list(range(len(sel)))),
                     "ci95": _ci([_task(r["key"]) for r in sel], k3),
                     "real_minus_L0": float(np.mean(real - l0)),
                     "L3_minus_L0": float(np.mean(l3 - l0))}
    if k1.get("ci95") is None:
        out["reading"] = None
    elif k1["ci95"][0] <= 0:
        out["reading"] = "content-blind"
    elif tau_star and k1["mean"] >= tau_star and out["K2"]["holds"]:
        out["reading"] = "content-sensitive"
    else:
        out["reading"] = "content-sensitive-below-noise-floor"
    if placebo_vals is not None:  # re-score check: ladder L0 vs the existing placebo reading
        pairs_l0 = []
        for key, res in ladder.items():
            donor = res.get("l0_donor")
            lv = {r["key"]: r.get("aev_ll") for r in res.get("rows", []) if r["kind"] == "ladder"}
            f5 = [r for r in res.get("rows", []) if r["kind"] == "real_f5"]
            if donor and f5 and lv.get("L0") is not None:
                ref = placebo_vals.get((key, f5[0]["key"]))
                if ref is not None:
                    pairs_l0.append((ref, lv["L0"]))
        if pairs_l0:
            a = np.asarray([p[0] for p in pairs_l0])
            b = np.asarray([p[1] for p in pairs_l0])
            out["L0_rescore"] = {"n": len(a), "spearman": safe_spearman(a, b),
                                 "max_abs_diff": float(np.max(np.abs(a - b))),
                                 "share_within_1e-3": float(np.mean(np.abs(a - b) < 1e-3))}
    return out


def control_arms(run: Path, ladder: dict[str, dict], points: list[dict]) -> dict | None:
    """N3: GOLD_HINT / WRONG_HINT vs NONE (paired by checkpoint x seed), and the dose-response
    with the ladder cards' values added to the original RQ2 points."""
    from .analysis import _f2p_fraction

    ctl_path = run / "validate_controls.jsonl"
    if not ctl_path.exists():
        return None
    res, f2p, terms = {}, {}, defaultdict(lambda: defaultdict(int))
    for path in (run / "validate.jsonl", ctl_path):
        for line in path.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if path == ctl_path or r["arm"] == "NONE":
                terms[r["arm"]][r.get("termination", "?")] += 1
            if r["grade"]["status"] not in ("resolved", "unresolved"):
                continue
            k = (r["checkpoint_key"], r["arm"], r["seed"])
            res[k] = int(r["grade"]["status"] == "resolved")
            frac = _f2p_fraction(r["grade"])
            if frac is not None:
                f2p[k] = frac
    out = {"terminations": {a: dict(v) for a, v in terms.items()}}
    for arm in ("GOLD_HINT", "WRONG_HINT"):
        pairs = sorted((c, s) for (c, a, s) in res if a == arm and (c, "NONE", s) in res)
        if not pairs:
            continue
        a = [res[(c, arm, s)] for c, s in pairs]
        b = [res[(c, "NONE", s)] for c, s in pairs]
        cl = [_task(c) for c, _ in pairs]
        block = {"resolved": {k: (list(v) if isinstance(v, tuple) else v) for k, v in
                              paired_contrast(a, b, cl, N_BOOT).items()}}
        fp = [(c, s) for c, s in pairs if (c, arm, s) in f2p and (c, "NONE", s) in f2p]
        if fp:
            d = np.asarray([f2p[(c, arm, s)] - f2p[(c, "NONE", s)] for c, s in fp])
            block["f2p"] = {"n": len(d), "mean_difference": float(d.mean()),
                            "ci95": _ci([_task(c) for c, _ in fp], lambda i, d=d: float(
                                d[i].mean()))}
        ci = block["resolved"].get("ci95")
        if arm == "GOLD_HINT":
            block["detects_effect"] = bool(ci and ci[0] > 0 and block["resolved"]["mcnemar_p"]
                                           < 0.05)
        else:
            block["detects_harm"] = bool(ci and ci[1] < 0)
        out[arm] = block
    # dose-response: original points plus one point per checkpoint and control arm
    dose = [dict(p) for p in points]
    for arm, level in (("GOLD_HINT", "L3"), ("WRONG_HINT", "L1")):
        for ckpt in sorted({c for (c, a, _) in res if a == arm}):
            seeds = [s for (c, a, s) in res if c == ckpt and a == arm and (c, "NONE", s) in res]
            value = next((r["aev_ll"] for r in ladder.get(ckpt, {}).get("rows", [])
                          if r["kind"] == "ladder" and r["key"] == level), None)
            if not seeds or value is None:
                continue
            p = {"checkpoint": ckpt, "arm": arm, "aev_ll": value,
                 "d_resolved": float(np.mean([res[(ckpt, arm, s)] for s in seeds])
                                     - np.mean([res[(ckpt, "NONE", s)] for s in seeds])),
                 "d_f2p": None}
            fs = [s for s in seeds if (ckpt, arm, s) in f2p and (ckpt, "NONE", s) in f2p]
            if fs:
                p["d_f2p"] = float(np.mean([f2p[(ckpt, arm, s)] for s in fs])
                                   - np.mean([f2p[(ckpt, "NONE", s)] for s in fs]))
            dose.append(p)
    out["dose_response"] = {}
    for y in ("d_resolved", "d_f2p"):
        pts = [p for p in dose if p.get(y) is not None and p.get("aev_ll") is not None]
        if len(pts) >= 5:
            x = np.asarray([p["aev_ll"] for p in pts])
            yv = np.asarray([p[y] for p in pts])
            cl = [_task(p["checkpoint"]) for p in pts]
            out["dose_response"][y] = {
                "n": len(pts), "spearman": safe_spearman(x, yv),
                "ci95": _ci(cl, lambda i, x=x, yv=yv: safe_spearman(x[i], yv[i]))}
    return out


def component_criterion(run: Path, t: Table, points: list[dict]) -> dict | None:
    """N4b: which part of the label, if any, carries criterion validity? Standardized OLS of the
    outcome delta on checkpoint receptiveness (mean cross-task placebo value at the checkpoint)
    and the placebo-adjusted value PA = X - P_item; checkpoint-clustered bootstrap. Estimates
    only."""
    plan = {c["key"]: c for c in read_json(run / "validate_plan.json")}
    pl = t.values.get("actor1:placebo_crosstask", {})
    by_ckpt = defaultdict(list)
    for (key, _), v in pl.items():
        by_ckpt[key].append(v)
    rows = []
    for p in points:
        if p["arm"] not in ("TOP", "BOTTOM"):
            continue
        eid = plan[p["checkpoint"]]["top" if p["arm"] == "TOP" else "bottom"]["evidence_id"]
        p_item = pl.get((p["checkpoint"], eid))
        if p_item is None or not by_ckpt.get(p["checkpoint"]):
            continue
        rows.append({"ckpt": p["checkpoint"], "R": float(np.mean(by_ckpt[p["checkpoint"]])),
                     "PA": p["aev_ll"] - p_item, "d_resolved": p["d_resolved"],
                     "d_f2p": p.get("d_f2p")})
    if len(rows) < 8:
        return None
    out = {"n": len(rows)}
    for y in ("d_resolved", "d_f2p"):
        sel = [r for r in rows if r[y] is not None]
        X = np.asarray([[r["R"], r["PA"]] for r in sel], dtype=float)
        Y = np.asarray([r[y] for r in sel], dtype=float)
        cl = [r["ckpt"] for r in sel]

        def fit(i, which, X=X, Y=Y):
            xs, ys = X[i], Y[i]
            sd = xs.std(axis=0, ddof=1)
            sy = ys.std(ddof=1)
            if np.any(sd == 0) or sy == 0:
                return None
            Z = np.column_stack([np.ones(len(i)), (xs - xs.mean(0)) / sd])
            beta = np.linalg.lstsq(Z, (ys - ys.mean()) / sy, rcond=None)[0]
            return float(beta[1 if which == "R" else 2])
        block = {"n": len(sel), "share_zero": float(np.mean(Y == 0))}
        for which in ("R", "PA"):
            block[f"beta_{which}"] = fit(list(range(len(sel))), which)
            block[f"beta_{which}_ci95"] = _ci(cl, lambda i, w=which: fit(i, w))
        out[y] = block
    return out


def transfer_check(run: Path, other_label_dir: Path, points: list[dict], t: Table,
                   name: str = "actor3") -> dict | None:
    """N4c: the base model's label (actor 3) of the delivered evidence vs actor 1's outcomes."""
    plan = {c["key"]: c for c in read_json(run / "validate_plan.json")}
    vals = t.values.get(name, {})
    pts = []
    for p in points:
        if p["arm"] == "ALL":
            path = other_label_dir / f"{p['checkpoint']}.json"
            if not path.exists():
                continue
            label = read_json(path)
            x = next((r["aev_ll"] for r in label["rows"] if r["kind"] == "family_subset"
                      and r["key"] == label["families"]), None)
        else:
            eid = plan[p["checkpoint"]]["top" if p["arm"] == "TOP" else "bottom"]["evidence_id"]
            x = vals.get((p["checkpoint"], eid))
        if x is not None:
            pts.append({**p, "x": x})
    if len(pts) < 5:
        return None
    out = {"n": len(pts)}
    for y in ("d_resolved", "d_f2p"):
        sel = [p for p in pts if p.get(y) is not None]
        x = np.asarray([p["x"] for p in sel])
        yv = np.asarray([p[y] for p in sel])
        cl = [_task(p["checkpoint"]) for p in sel]
        out[y] = {"n": len(sel), "spearman": safe_spearman(x, yv),
                  "ci95": _ci(cl, lambda i, x=x, yv=yv: safe_spearman(x[i], yv[i]))}
    return out


def gap_budget(observed: float | None, r_y: float | None, share_s: float | None,
               share_sf: float | None, transfer: float | None) -> dict | None:
    """N5: from a perfect label (rho = 1) to the observed correlation, multiplying through the
    attenuation each step can explain."""
    if r_y is None:
        return None
    steps = [{"step": "perfect label", "rho": 1.0},
             {"step": "outcome reliability (x sqrt r_y)", "rho": math.sqrt(max(r_y, 0.0))}]
    if share_sf is not None:
        steps.append({"step": "label composition: content incl. card-specific (x sqrt(S+F))",
                      "rho": steps[-1]["rho"] * math.sqrt(max(share_sf, 0.0))})
    if share_s is not None:
        steps.append({"step": "label composition: format-invariant content (x sqrt S)",
                      "rho": steps[1]["rho"] * math.sqrt(max(share_s, 0.0))})
    if transfer is not None:
        steps.append({"step": "label scored by the base model (x rho A1-A3)",
                      "rho": steps[-1]["rho"] * max(transfer, 0.0)})
    content = next((s["rho"] for s in steps if "sqrt S)" in s["step"]), None)
    return {"steps": steps, "observed": observed,
            # P3: could rho >= 0.3 be observed at all? (perfect label; content-only label)
            "reachable_perfect_label": bool(steps[1]["rho"] >= EQUIVALENCE_MARGIN),
            "reachable_content_only": (None if content is None
                                       else bool(content >= EQUIVALENCE_MARGIN))}


def pilot_rescore(pilot_run: Path, fp8_dir: Path) -> dict | None:
    """G2: the pilot's items scored by the pilot's NF4 HF server vs the v4 FP8 vLLM engine."""
    if not pilot_run.exists() or not fp8_dir.exists():
        return None
    t = Table(pilot_run)
    t.load_labels("nf4", pilot_run / "labels")
    t.load_labels("fp8", fp8_dir)
    res = agreement(t, "nf4", "fp8")
    if not res:
        return None
    return {**res, "harm_nf4": res["harm_a"], "harm_fp8": res["harm_b"]}


def validity_card(rep: dict, actor: str) -> dict:
    """N6: one summary per actor of the validity checks that exist for it."""
    rel = rep.get("reliability", {})
    cross = rep.get("cross_actor", {})
    card = {"actor": actor}
    for v in ("standard", "paraphrase", "format"):
        r = rel.get(f"{actor}:{v}")
        card[f"reliability_{v}"] = r["spearman"] if r else None
    for v in ("placebo_crosstask", "placebo_length"):
        r = rep.get("placebo", {}).get(f"{actor}:{v}")
        card[f"{v}_spearman"] = r["spearman_real_placebo"] if r else None
        card[f"{v}_content_effect"] = r["content_effect_mean"] if r else None
    for pair, r in cross.items():
        if actor in pair.split("~") and r:
            other = [a for a in pair.split("~") if a != actor][0]
            card[f"agreement_{other}"] = r["spearman"]
    dist = (rep.get("distributions") or {}).get(actor if actor == "actor1" else actor) or {}
    harm0 = next((r for r in dist.get("thresholds", []) if r["tau"] == 0.0), None)
    card["harm"] = harm0["harm"] if harm0 else None
    if actor == "actor1":
        n1 = (rep.get("n1") or {}).get("all") or {}
        card.update({f"component_{k}": n1.get(k) for k in ("R", "S", "F", "noise")})
        c4 = (rep.get("c4") or {}).get("resolved") or {}
        card["outcome_r_y"] = c4.get("r_y")
        card["ceiling_paraphrase"] = c4.get("ceiling_paraphrase")
        card["h2_spearman"] = (rep.get("rq2_extended") or {}).get("primary", {}).get("spearman")
    lad = (rep.get("n2") or {}).get(actor, {}).get("aev_ll") or {}
    card["K1_L3_minus_L0"] = (lad.get("K1") or {}).get("mean")
    card["K2_holds"] = (lad.get("K2") or {}).get("holds")
    card["K3_ratio"] = (lad.get("K3") or {}).get("ratio")
    return card


def post_hoc(run: Path, t: Table, rep: dict, scorers: dict[str, Path], actors: dict[str, Path],
             pilot: Path | None = None, pilot_fp8: Path | None = None) -> dict:
    """All fix-plan analyses on top of the existing extended report."""
    out: dict = {}
    nf = rep.get("noise_floor") or {}
    tau = nf.get("tau_star")
    rel = rep.get("reliability", {})
    r_para = (rel.get("actor1:paraphrase") or {}).get("spearman")
    r_fmt = (rel.get("actor1:format") or {}).get("spearman")
    obs = _keys_where(t, lambda f: f in OBSERVED)
    opn = _keys_where(t, lambda f: f not in OBSERVED)
    out["c1"] = {"rin": c1_decomposition(t), "raw": c1_decomposition(t, scale="raw")}
    out["n1"] = {"all": n1_components(t), "raw": n1_components(t, scale="raw"),
                 "observed": n1_components(t, only=obs),
                 "model_written": n1_components(t, only=opn)}
    if "actor1" in scorers:
        out["c2"] = h1b_noise_null(run, t, scorers["actor1"] / "variants" / t.study_id / "order")
    out["c3"] = {"v4": gold_only_harm(run, t.keep)}
    if pilot is not None and (pilot / "labels").exists():
        out["c3"]["pilot"] = gold_only_harm(pilot)
    out["c4"] = outcome_reliability(run, {"paraphrase": r_para, "format": r_fmt})
    base_of = {"actor1": "actor1", **{a: a for a in actors}}
    r3 = {"format": (r_fmt, (rel.get("actor3:format") or {}).get("spearman")),
          "paraphrase": (r_para, (rel.get("actor3:paraphrase") or {}).get("spearman"))}
    out["c5"] = cross_actor_common(t, base_of, r3)
    out["c6"] = observed_slice(t)
    points = _rq2_points(run, t) if (run / "validate.jsonl").exists() else []
    out["c7"] = receptiveness_vs_outcome(run, t, points)
    out["c8"] = checkpoint_stage(run, t)
    out["n4a"] = contrast_audit(run, tau)
    ladders = {}
    for name, sdir in scorers.items():
        lad = load_ladder(sdir / "variants" / t.study_id / "ladder", t.keep)
        if lad:
            ladders[name] = lad
    out["n2"] = {name: {v: ladder_tests(lad, tau, v, t.values.get(f"{name}:placebo_crosstask")
                                        if v == "aev_ll" else None)
                        for v in ("aev_ll", "aev_gold")} for name, lad in ladders.items()}
    if "actor1" in ladders:
        out["n3"] = control_arms(run, ladders["actor1"], points)
    out["n4b"] = component_criterion(run, t, points) if points else None
    if "actor3" in actors and points:
        out["n4c"] = transfer_check(run, actors["actor3"] / "cross_labels" / t.study_id, points,
                                    t, "actor3")
    n1 = (out["n1"] or {}).get("all") or {}
    c4r = (out["c4"] or {}).get("resolved") or {}
    a13 = (((out["c5"] or {}).get("pairs") or {}).get("actor1~actor3") or {}).get("spearman")
    s, f = n1.get("S"), n1.get("F")
    out["n5"] = gap_budget((rep.get("rq2_extended") or {}).get("primary", {}).get("spearman"),
                           c4r.get("r_y"), s, (s + f) if s is not None and f is not None
                           else None, a13)
    if pilot is not None and pilot_fp8 is not None:
        out["g2"] = pilot_rescore(pilot, pilot_fp8)
    return out


def contrast_audit(run: Path, tau_star: float | None) -> dict | None:
    """N4a: what the RQ2 TOP/BOTTOM contrast compared."""
    path = run / "validate_plan.json"
    if not path.exists() or not tau_star:
        return None
    plan = read_json(path)
    n_items, fams, gaps = [], [], []
    for c in plan:
        label = read_json(run / "labels" / f"{c['key']}.json")
        n_items.append(sum(r["aev_single"] is not None for r in label["items"]))
        fams.append({c["top"]["family"], c["bottom"]["family"]})
        gaps.append(c["top"]["aev_single"] - c["bottom"]["aev_single"])
    gaps = np.asarray(gaps)
    return {"n_checkpoints": len(plan),
            "items_per_checkpoint": {str(k): n_items.count(k) for k in sorted(set(n_items))},
            "share_two_items": float(np.mean(np.asarray(n_items) == 2)),
            "share_f5_f6": float(np.mean([f == {"F5", "F6"} for f in fams])),
            "gap_min": float(gaps.min()), "gap_median": float(np.median(gaps)),
            "gap_max": float(gaps.max()),
            "threshold": math.sqrt(2) * tau_star,
            "share_gap_beyond": float(np.mean(gaps > math.sqrt(2) * tau_star)),
            "share_gap_beyond_tau": float(np.mean(gaps > tau_star))}


# --- driver ---------------------------------------------------------------------------------------
def build(run: Path, cfg, actors: dict[str, Path], scorers: dict[str, Path],
          curve: bool = True, pilot: Path | None = None, pilot_fp8: Path | None = None) -> dict:
    t = Table(run)
    t.load_labels("actor1", run / "labels")
    loaded = {"actor1": len(t.values.get("actor1", {}))}
    for name, other in actors.items():
        t.load_labels(name, other / "cross_labels" / t.study_id)
        loaded[name] = len(t.values.get(name, {}))
    variants_meta = {}
    for name, sdir in scorers.items():
        base = sdir / "variants" / t.study_id
        t.load_labels(f"{name}:standard", base / "standard")
        for v in ("format", "paraphrase", "placebo_crosstask", "placebo_length",
                  "placebo_crosstask_format", "placebo_crosstask_2"):
            if (base / v).exists():
                variants_meta[f"{name}:{v}"] = t.load_variant(f"{name}:{v}", base / v)
    names = sorted(t.values)
    out: dict = {"study_id": t.study_id, "measurements": {n: len(t.values[n]) for n in names},
                 "variants": variants_meta}

    out["distributions"] = {n: distribution(t, n) for n in names}

    # reliability ceiling (within actor) and cross-actor agreement
    within = {}
    for name in scorers:
        # the reference reading: actor 1's original labels; another actor's cross-labels
        own = "actor1" if name == "actor1" else (name if name in t.values
                                                 else f"{name}:standard")
        for v in ("standard", "format", "paraphrase"):
            other = f"{name}:{v}"
            if other in t.values and own in t.values and own != other:
                within[f"{name}:{v}"] = agreement(t, own, other)
    out["reliability"] = within
    base_of = {"actor1": "actor1", **{a: a for a in actors}}
    for a in actors:
        if f"{a}:standard" in t.values:
            base_of[a] = f"{a}:standard"
    cross = {}
    names_actor = list(base_of)
    for i, a in enumerate(names_actor):
        for b in names_actor[i + 1:]:
            cross[f"{a}~{b}"] = agreement(t, base_of[a], base_of[b])
    out["cross_actor"] = cross
    # disattenuated agreement where both reliabilities (format variant) exist
    rel = {a: (within.get(f"{a}:format") or {}).get("spearman") for a in names_actor}
    dis = {}
    for pair, res in cross.items():
        if not res or res["spearman"] is None:
            continue
        a, b = pair.split("~")
        if rel.get(a) and rel.get(b) and rel[a] > 0 and rel[b] > 0:
            dis[pair] = res["spearman"] / math.sqrt(rel[a] * rel[b])
    out["cross_actor_disattenuated"] = dis
    # the same with the format-preserving (paraphrase) reliability, where both exist
    rel_p = {a: (within.get(f"{a}:paraphrase") or {}).get("spearman") for a in names_actor}
    out["cross_actor_disattenuated_paraphrase"] = {
        pair: res["spearman"] / math.sqrt(rel_p[pair.split("~")[0]] * rel_p[pair.split("~")[1]])
        for pair, res in cross.items()
        if res and res["spearman"] is not None and all(
            (rel_p.get(a) or 0) > 0 for a in pair.split("~"))}

    # noise floor from the meaning-preserving re-render of actor 1
    noise = (within.get("actor1:format") or {}).get("noise_sd")
    out["noise_floor"] = None
    if noise:
        tau_star = 1.96 * noise
        x = np.asarray(list(t.values["actor1"].values()))
        out["noise_floor"] = {"noise_sd": noise, "tau_star": tau_star,
                              "harm_beyond": float(np.mean(x < -tau_star)),
                              "help_beyond": float(np.mean(x > tau_star)),
                              "within": float(np.mean(np.abs(x) <= tau_star))}

    # placebo controls
    out["placebo"] = {}
    for name in scorers:
        real = "actor1" if name == "actor1" else (name if name in t.values
                                                  else f"{name}:standard")
        for v in ("placebo_crosstask", "placebo_length"):
            res = placebo(t, real, f"{name}:{v}")
            if res:
                out["placebo"][f"{name}:{v}"] = res

    # edit-token AEV
    edit = {}
    for n in names:
        if ":edit_" in n:
            base = n.split(":edit_")[0]
            edit[n] = {"vs_full_turn": agreement(t, base, n)}
    for i, a in enumerate(names_actor):
        for b in names_actor[i + 1:]:
            for f in ("new", "changed"):
                ea, eb = f"{base_of[a]}:edit_{f}", f"{base_of[b]}:edit_{f}"
                if ea in t.values and eb in t.values:
                    edit[f"{a}~{b}:edit_{f}"] = agreement(t, ea, eb)
    out["edit_token"] = edit

    out["rq2_extended"] = rq2_extended(
        run, t, {f: f"actor1:standard:edit_{f}" for f in ("new", "changed")})
    out["secondary_tests"] = secondary_tests(run, t, "actor1")
    offline = run / "analysis" / "offline.json"
    if offline.exists():
        pol = read_json(offline).get("offline_policies", {})
        out["policies"] = pol
    if curve:
        try:
            out["learning_curve"] = learning_curve(cfg)
        except Exception as exc:  # noqa: BLE001 - optional section
            out["learning_curve_error"] = f"{type(exc).__name__}: {exc}"
    # fix plan §5 / §13 (post hoc, specified before computation)
    out.update(post_hoc(run, t, out, scorers, actors, pilot, pilot_fp8))
    out["validity_cards"] = [validity_card(out, a) for a in names_actor]
    return out


def _f(x, d=3):
    if x is None:
        return "–"
    if isinstance(x, (list, tuple)) and len(x) == 2:
        return f"[{_f(x[0], d)}, {_f(x[1], d)}]"
    if isinstance(x, float):
        return f"{x:.{d}f}" if math.isfinite(x) else "–"
    return str(x)


def render_md(rep: dict) -> str:
    L = [f"# Extended analyses: {rep['study_id']}", "", "Generated by `python -m veritas.extended`.",
         "", "## Measurements (items)", ""]
    L += [f"- {k}: {v}" for k, v in rep["measurements"].items()]
    for k, v in rep.get("variants", {}).items():
        L.append(f"- variant {k}: {v['items']} items, {v['excluded']} excluded")
    L += ["", "## Harm and help beyond a threshold (repository-clustered 95% CI)", ""]
    for name, d in rep["distributions"].items():
        if not d:
            continue
        L += [f"### {name} (n={d['n']}, median {_f(d['median'])}, IQR [{_f(d['q25'])}, "
              f"{_f(d['q75'])}])", "", "| τ | harmful | 95% CI | helpful | 95% CI | neutral | "
              "harm:help | 95% CI |", "|---|---|---|---|---|---|---|---|"]
        for r in d["thresholds"]:
            L.append(f"| {r['tau']} | {_f(r['harm'])} | {_f(r['harm_ci95'])} | {_f(r['help'])} | "
                     f"{_f(r['help_ci95'])} | {_f(r['neutral'])} | {_f(r['ratio'], 2)} | "
                     f"{_f(r['ratio_ci95'], 2)} |")
        L.append("")
    if rep.get("noise_floor"):
        nf = rep["noise_floor"]
        L += ["## Noise floor (actor 1, format re-render)", "",
              f"noise SD {_f(nf['noise_sd'], 4)}; τ* = 1.96·SD = {_f(nf['tau_star'], 4)}; "
              f"harmful beyond τ*: {_f(nf['harm_beyond'])}, helpful beyond τ*: "
              f"{_f(nf['help_beyond'])}, within ±τ*: {_f(nf['within'])}", ""]

    def agree_rows(title, d):
        rows = ["| pair | n | Spearman | 95% CI | sign agreement | 95% CI | harm a | harm b | "
                "noise SD |", "|---|---|---|---|---|---|---|---|---|"]
        for k, r in d.items():
            if r:
                rows.append(f"| {k} | {r['n']} | {_f(r['spearman'])} | {_f(r['spearman_ci95'])} | "
                            f"{_f(r['sign_agreement'])} | {_f(r['sign_agreement_ci95'])} | "
                            f"{_f(r['harm_a'])} | {_f(r['harm_b'])} | {_f(r['noise_sd'], 4)} |")
        return [f"## {title}", ""] + rows + [""]
    L += agree_rows("Within-actor reliability (task-clustered CI)", rep["reliability"])
    L += agree_rows("Cross-actor agreement", rep["cross_actor"])
    if rep.get("cross_actor_disattenuated"):
        L += ["Disattenuated Spearman (÷√(rel_a·rel_b), format reliability): " + ", ".join(
            f"{k} {_f(v)}" for k, v in rep["cross_actor_disattenuated"].items()), ""]
    if rep.get("placebo"):
        L += ["## Placebo controls", "", "| placebo | n | harm real | harm placebo | 95% CI | "
              "mean real | mean placebo | ρ(real, placebo) | 95% CI | content effect | 95% CI |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for k, r in rep["placebo"].items():
            L.append(f"| {k} | {r['n']} | {_f(r['harm_real'])} | {_f(r['harm_placebo'])} | "
                     f"{_f(r['harm_placebo_ci95'])} | {_f(r['mean_real'], 4)} | "
                     f"{_f(r['mean_placebo'], 4)} | {_f(r['spearman_real_placebo'])} | "
                     f"{_f(r['spearman_ci95'])} | {_f(r['content_effect_mean'], 4)} | "
                     f"{_f(r['content_effect_ci95'], 4)} |")
        L.append("")
    if rep.get("edit_token"):
        flat = {}
        for k, v in rep["edit_token"].items():
            flat[k] = v.get("vs_full_turn") if isinstance(v, dict) and "vs_full_turn" in v else v
        L += agree_rows("Edit-token AEV (agreement with full-turn AEV; cross-actor)", flat)
    r2 = rep.get("rq2_extended") or {}
    if r2:
        L += ["## RQ2: bounded null and sensitivity (Spearman with ΔResolved unless noted)", "",
              f"Equivalence margin ±{r2.get('equivalence_margin')} (pre-registered threshold).",
              "", "| analysis | n | Spearman | 95% CI | 90% CI | equivalent | share zero |",
              "|---|---|---|---|---|---|---|"]
        for k, r in r2.items():
            if isinstance(r, dict) and "n" in r:
                L.append(f"| {k} | {r['n']} | {_f(r.get('spearman'))} | {_f(r.get('ci95'))} | "
                         f"{_f(r.get('ci90'))} | {r.get('equivalent_within_margin', '–')} | "
                         f"{_f(r.get('share_zero'))} |")
        L.append("")
    if rep.get("secondary_tests"):
        L += ["## Secondary RQ1 tests (exploratory; Holm across this family)", "",
              "| test | 2×2 table | p | p (Holm) |", "|---|---|---|---|"]
        for k, r in rep["secondary_tests"].items():
            L.append(f"| {k} | {r['table']} | {_f(r['p'])} | {_f(r['p_holm'])} |")
        L.append("")
    if rep.get("learning_curve"):
        L += ["## Probe learning curve (logistic; mean over 3 task subsamples)", "",
              "| features | share of tasks | tasks | AUROC | SD |", "|---|---|---|---|---|"]
        for r in rep["learning_curve"]:
            L.append(f"| {r['features']} | {r['fraction']} | {r['n_tasks']} | "
                     f"{_f(r['auroc_mean'])} | {_f(r['auroc_sd'])} |")
    L += render_post_hoc(rep)
    return "\n".join(L) + "\n"


def render_post_hoc(rep: dict) -> list[str]:
    """Markdown for the fix-plan analyses (post hoc, specified before computation)."""
    L = ["", "# Post hoc analyses (fix plan; docs/PREREG_ADDENDUM_2026-12-05.md)", ""]
    a = rep.get("n4a")
    if a:
        L += ["## N4a: RQ2 contrast audit", "",
              f"{a['n_checkpoints']} checkpoints; items per checkpoint {a['items_per_checkpoint']}; "
              f"TOP/BOTTOM = {{F5, F6}} at {_f(a['share_f5_f6'])}; gap median {_f(a['gap_median'])} "
              f"(max {_f(a['gap_max'])}); share beyond √2·τ* = {_f(a['threshold'])}: "
              f"{_f(a['share_gap_beyond'])}", ""]
    for key, title in (("rin", "RIN scores"), ("raw", "raw values")):
        c = (rep.get("c1") or {}).get(key)
        if c:
            L += [f"## C1: decomposition as first planned ({title}; superseded by N1), n={c['n']}",
                  "", "| part | share of Var(X) | 95% CI |", "|---|---|---|"]
            L += [f"| {w} | {_f(c[w])} | {_f(c[w + '_ci95'])} |"
                  for w in ("checkpoint", "content", "format", "residual")]
            L.append("")
    for key, res in (rep.get("n1") or {}).items():
        if not res:
            continue
        L += [f"## N1: variance components ({key}; {res['scale']}), n={res['n']}, "
              f"reading ({res.get('reading')})", "", "| component | estimate | 95% CI |",
              "|---|---|---|"]
        for k in ("R", "R_format", "S", "F", "noise", "r_placebo", "rho_x_placebo",
                  "r_x_paraphrase", "r_D_paraphrase", "r_x_format", "r_D_format"):
            L.append(f"| {k} | {_f(res.get(k))} | {_f(res.get(k + '_ci95'))} |")
        L.append("")
    c2 = rep.get("c2")
    if c2:
        L += ["## C2: H1b against an exchangeable-noise null", "",
              f"σ_set {_f(c2['sigma_set'], 4)} ({c2['n_subset_pairs']} subset pairs); observed "
              f"{_f(c2['observed'])} vs null mean {_f(c2['null_mean'])} [2.5–97.5%: "
              f"{_f(c2['null_q025'])}, {_f(c2['null_q975'])}], P(null ≥ obs) "
              f"{_f(c2['p_null_ge_observed'])}; noise-aware share {_f(c2['noise_aware_share'])} "
              f"{_f(c2['noise_aware_ci95'])}; holds beyond noise: {c2['holds_beyond_noise']}", ""]
    for run_name, c3 in (rep.get("c3") or {}).items():
        if not c3:
            continue
        L += [f"## C3: gold-only vs all-passing harm ({run_name})", "",
              "| items | n | harm gold-only | 95% CI | harm all-passing | 95% CI | multi-ref |",
              "|---|---|---|---|---|---|---|"]
        for k, b in c3.items():
            if b:
                L.append(f"| {k} | {b['n']} | {_f(b['harm_gold'])} | {_f(b['harm_gold_ci95'])} | "
                         f"{_f(b['harm_all_passing'])} | {_f(b['harm_all_passing_ci95'])} | "
                         f"{_f(b['share_multi_reference'])} |")
        L.append("")
    c4 = rep.get("c4")
    if c4:
        L += ["## C4: outcome reliability and attenuation ceiling", "",
              "| outcome | n | split-half r | 95% CI | r_y | ceiling (para) | ceiling (format) |",
              "|---|---|---|---|---|---|---|"]
        for k in ("resolved", "f2p"):
            b = c4.get(k) or {}
            L.append(f"| {k} | {b.get('n')} | {_f(b.get('split_half_r'))} | "
                     f"{_f(b.get('split_half_r_ci95'))} | {_f(b.get('r_y'))} | "
                     f"{_f(b.get('ceiling_paraphrase'))} | {_f(b.get('ceiling_format'))} |")
        L.append("")
    c5 = rep.get("c5")
    if c5:
        L += [f"## C5: cross-actor agreement on the {c5['n']} items all actors scored", ""]
        L += [f"- {k}: ρ {_f(r['spearman'])} {_f(r['spearman_ci95'])}"
              for k, r in c5["pairs"].items() if r]
        L += [f"- disattenuated {k}: {_f(v)}" for k, v in c5.get("disattenuated", {}).items()]
        L.append("")
    c6 = rep.get("c6")
    if c6:
        L += ["## C6: observed vs model-written items", "",
              "| slice | n | harm | 95% CI | placebo content effect | format ρ | paraphrase ρ | "
              "A1–A3 ρ |", "|---|---|---|---|---|---|---|---|"]
        for k in ("observed", "model_written"):
            b = c6[k]
            g = lambda d, f: (d or {}).get(f)  # noqa: E731
            L.append(f"| {k} | {b['n']} | {_f(b.get('harm'))} | {_f(b.get('harm_ci95'))} | "
                     f"{_f(g(b['placebo_crosstask'], 'content_effect_mean'), 4)} | "
                     f"{_f(g(b['format_reliability'], 'spearman'))} | "
                     f"{_f(g(b['paraphrase_reliability'], 'spearman'))} | "
                     f"{_f(g(b['actor1~actor3'], 'spearman'))} |")
        L += ["", f"share model-written: {_f(c6.get('share_model_written'))}", ""]
    c7 = rep.get("c7")
    if c7:
        L += ["## C7 (exploratory): checkpoint receptiveness vs ALL − NONE", ""]
        L += [f"- {y}: ρ {_f(c7[y]['spearman'])} {_f(c7[y]['ci95'])} (n={c7[y]['n']})"
              for y in ("d_resolved", "d_f2p") if c7.get(y)]
        L.append("")
    c8 = rep.get("c8")
    if c8:
        L += ["## C8: checkpoint stage", "",
              f"{c8['n_checkpoints']} checkpoints; diff touches a gold file at "
              f"{_f(c8['share_on_gold'])}"]
        for k in ("on_gold", "not_on_gold"):
            b = c8[k]
            L.append(f"- {k}: {b['n_checkpoints']} checkpoints, {b['n_items']} items, harm "
                     f"{_f(b['harm'])}, placebo ρ {_f(b['placebo_spearman'])} "
                     f"{_f(b['placebo_spearman_ci95'])}")
        L.append("")
    for actor, by_value in (rep.get("n2") or {}).items():
        for value, n2 in by_value.items():
            if not n2:
                continue
            L += [f"## N2: gold-location ladder ({actor}, {value}); reading: {n2.get('reading')}",
                  "", "| level | n | mean | median | share > 0 |", "|---|---|---|---|---|"]
            for lvl, b in n2["levels"].items():
                L.append(f"| {lvl} | {b['n']} | {_f(b['mean'], 4)} | {_f(b['median'], 4)} | "
                         f"{_f(b['share_positive'])} |")
            k1, k2, k3 = n2.get("K1") or {}, n2.get("K2") or {}, n2.get("K3") or {}
            L += ["", f"- K1 L3 − L0: {_f(k1.get('mean'), 4)} {_f(k1.get('ci95'), 4)} "
                      f"(= {_f(k1.get('mean_in_tau_star'), 2)} τ*; n={k1.get('n')})",
                  f"- K2 slope: {_f((k2.get('slope') or {}).get('mean'), 4)} "
                  f"{_f((k2.get('slope') or {}).get('ci95'), 4)}; L3−L2 "
                  f"{_f((k2.get('L3_minus_L2') or {}).get('mean'), 4)} "
                  f"{_f((k2.get('L3_minus_L2') or {}).get('ci95'), 4)}; L2−L1 "
                  f"{_f((k2.get('L2_minus_L1') or {}).get('mean'), 4)} "
                  f"{_f((k2.get('L2_minus_L1') or {}).get('ci95'), 4)}; holds: {k2.get('holds')}",
                  f"- K3 ratio: {_f(k3.get('ratio'))} {_f(k3.get('ci95'))} (n={k3.get('n')})"]
            if n2.get("L0_rescore"):
                r0 = n2["L0_rescore"]
                L.append(f"- L0 re-score vs existing placebo: ρ {_f(r0['spearman'])}, max |Δ| "
                         f"{_f(r0['max_abs_diff'], 5)} (n={r0['n']})")
            L.append("")
    n3 = rep.get("n3")
    if n3:
        L += ["## N3: instrument-sensitivity arms vs NONE", ""]
        for arm in ("GOLD_HINT", "WRONG_HINT"):
            b = n3.get(arm)
            if not b:
                continue
            r = b["resolved"]
            L.append(f"- {arm}: resolved {_f(r['rate_a'])} vs NONE {_f(r['rate_b'])}, "
                     f"Δ {_f(r['difference'])} {_f(r['ci95'])}, McNemar p {_f(r['mcnemar_p'])} "
                     f"(n={r['n']}); ΔF2P {_f((b.get('f2p') or {}).get('mean_difference'))} "
                     f"{_f((b.get('f2p') or {}).get('ci95'))}; "
                     + (f"detects effect: {b['detects_effect']}" if "detects_effect" in b
                        else f"detects harm: {b.get('detects_harm')}"))
        for y, d in (n3.get("dose_response") or {}).items():
            L.append(f"- dose–response {y}: ρ {_f(d['spearman'])} {_f(d['ci95'])} (n={d['n']})")
        L += [f"- terminations: {n3.get('terminations')}", ""]
    n4b = rep.get("n4b")
    if n4b:
        L += ["## N4b: component criterion test (standardized OLS; estimates only)", ""]
        for y in ("d_resolved", "d_f2p"):
            b = n4b.get(y)
            if b:
                L.append(f"- {y} (n={b['n']}, zero {_f(b['share_zero'])}): β_R "
                         f"{_f(b['beta_R'])} {_f(b['beta_R_ci95'])}; β_PA {_f(b['beta_PA'])} "
                         f"{_f(b['beta_PA_ci95'])}")
        L.append("")
    n4c = rep.get("n4c")
    if n4c:
        L += ["## N4c: base-model label vs actor 1's branch outcomes", ""]
        L += [f"- {y}: ρ {_f(n4c[y]['spearman'])} {_f(n4c[y]['ci95'])} (n={n4c[y]['n']})"
              for y in ("d_resolved", "d_f2p") if n4c.get(y)]
        L.append("")
    n5 = rep.get("n5")
    if n5:
        L += ["## N5: gap budget", ""]
        L += [f"- {st['step']}: {_f(st['rho'])}" for st in n5["steps"]]
        L += [f"- observed: {_f(n5['observed'])}; ρ ≥ 0.3 reachable with a perfect label: "
              f"{n5['reachable_perfect_label']}, with a content-only label: "
              f"{n5['reachable_content_only']}", ""]
    g2 = rep.get("g2")
    if g2:
        L += ["## G2: pilot items, NF4 HF server vs FP8 vLLM engine", "",
              f"n {g2['n']}; harm NF4 {_f(g2['harm_nf4'])} vs FP8 {_f(g2['harm_fp8'])}; ρ "
              f"{_f(g2['spearman'])} {_f(g2['spearman_ci95'])}; sign agreement "
              f"{_f(g2['sign_agreement'])}", ""]
    cards = rep.get("validity_cards") or []
    if cards:
        keys = sorted({k for c in cards for k in c if k != "actor"})
        L += ["## N6: validity cards", "", "| quantity | " + " | ".join(c["actor"] for c in cards)
              + " |", "|---|" + "---|" * len(cards)]
        for k in keys:
            L.append(f"| {k} | " + " | ".join(_f(c.get(k)) for c in cards) + " |")
        L.append("")
    return L


def main(argv=None) -> int:
    from .config import load_config

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    ap.add_argument("--actor", nargs="*", default=[], help="NAME=RUN_DIR (cross-labels)")
    ap.add_argument("--scorer", nargs="*", default=[], help="NAME=RUN_DIR (variants)")
    ap.add_argument("--no-curve", action="store_true")
    ap.add_argument("--pilot", help="pilot run directory (C3 gold-only harm, G2)")
    ap.add_argument("--pilot-fp8", help="the pilot re-scored on the v4 engine (G2): "
                    "SCORER_RUN/variants/<pilot study>/standard")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    parse = lambda xs: {x.split("=", 1)[0]: Path(x.split("=", 1)[1]) for x in xs}  # noqa: E731
    rep = build(cfg.run_dir, cfg, parse(args.actor), parse(args.scorer), not args.no_curve,
                Path(args.pilot) if args.pilot else None,
                Path(args.pilot_fp8) if args.pilot_fp8 else None)
    atomic_write_json(cfg.run_dir / "analysis" / "extended.json", rep)
    (cfg.run_dir / "analysis" / "extended.md").write_text(render_md(rep))
    from .paper import extended_tables

    (cfg.run_dir / "analysis" / "paper").mkdir(parents=True, exist_ok=True)
    (cfg.run_dir / "analysis" / "paper" / "tables_ext.tex").write_text(extended_tables(rep))
    print(render_md(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
