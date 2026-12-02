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

from .stats import cluster_bootstrap, holm, safe_spearman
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

    def pairs(self, a: str, b: str):
        va, vb = self.values.get(a, {}), self.values.get(b, {})
        keys = sorted(set(va) & set(vb))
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
                     "help": help_(idx), "help_ci95": _ci(cl, help_),
                     "neutral": 1 - harm(idx) - help_(idx), "ratio": ratio(idx),
                     "ratio_ci95": _ci(cl, ratio)})
    return {"n": len(x), "mean": float(x.mean()), "median": float(np.median(x)),
            "q25": float(np.percentile(x, 25)), "q75": float(np.percentile(x, 75)),
            "sd": float(x.std(ddof=1)) if len(x) > 1 else None, "thresholds": rows}


def agreement(t: Table, a: str, b: str) -> dict | None:
    keys, x, y = t.pairs(a, b)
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


def placebo(t: Table, real: str, fake: str) -> dict | None:
    keys, x, y = t.pairs(real, fake)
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


# --- driver ---------------------------------------------------------------------------------------
def build(run: Path, cfg, actors: dict[str, Path], scorers: dict[str, Path],
          curve: bool = True) -> dict:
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
        for v in ("format", "paraphrase", "placebo_crosstask", "placebo_length"):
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
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    from .config import load_config

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", required=True)
    ap.add_argument("--actor", nargs="*", default=[], help="NAME=RUN_DIR (cross-labels)")
    ap.add_argument("--scorer", nargs="*", default=[], help="NAME=RUN_DIR (variants)")
    ap.add_argument("--no-curve", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    parse = lambda xs: {x.split("=", 1)[0]: Path(x.split("=", 1)[1]) for x in xs}  # noqa: E731
    rep = build(cfg.run_dir, cfg, parse(args.actor), parse(args.scorer), not args.no_curve)
    atomic_write_json(cfg.run_dir / "analysis" / "extended.json", rep)
    (cfg.run_dir / "analysis" / "extended.md").write_text(render_md(rep))
    from .paper import extended_tables

    (cfg.run_dir / "analysis" / "paper").mkdir(parents=True, exist_ok=True)
    (cfg.run_dir / "analysis" / "paper" / "tables_ext.tex").write_text(extended_tables(rep))
    print(render_md(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
