"""RQ1-RQ4 analysis and the report (docs/ARCHITECTURE.md §7)."""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import fisher_exact

from .stats import (
    cluster_bootstrap,
    holm,
    mcnemar_pairs_needed,
    paired_contrast,
    ratio_contrast,
    safe_spearman,
)
from .util import atomic_write_json, atomic_write_text, read_json, read_jsonl


def _rows(path: Path) -> list[dict]:
    return list(read_jsonl(path)) if path.exists() else []


def _rate_ci(values: list[float], clusters: list[str], predicate, n_boot: int) -> dict:
    flags = np.asarray([1.0 if predicate(v) else 0.0 for v in values])
    if not len(flags):
        return {"n": 0, "rate": None, "ci95": None}
    ci = cluster_bootstrap(clusters, lambda idx: float(flags[idx].mean()), n_boot)
    return {"n": int(len(flags)), "rate": float(flags.mean()), "ci95": list(ci)}


def rq1(run: Path, splits: dict[str, str], repos: dict[str, str], n_boot: int) -> dict:
    items, item_repos, families = [], [], []
    summaries, shapley_by_family = [], defaultdict(list)
    bsg: dict[str, bool | None] = {}
    for path in sorted((run / "bsg").glob("*.json")) if (run / "bsg").exists() else []:
        bsg.update(read_json(path))
    two_by_two = Counter()
    multi = []  # (repository, kind) for checkpoints with >= 2 families
    for path in sorted((run / "labels").glob("*.json")) if (run / "labels").exists() else []:
        label = read_json(path)
        task_id = label["checkpoint_key"].rsplit("__", 2)[0]
        if splits.get(task_id) not in ("train", "dev"):
            continue
        for row in label["items"]:
            if row["aev_single"] is None:
                continue
            items.append(row["aev_single"])
            item_repos.append(repos[task_id])
            families.append(row["family"])
            disc = bsg.get(row["evidence_id"])
            if disc is not None:
                two_by_two[(bool(disc), row["aev_single"] > 0)] += 1
        if label.get("summary"):
            summaries.append(label["summary"])
            fams = label.get("families") or []
            if len(fams) >= 2:
                best = label["summary"]["best_subset"]
                kind = "empty" if not best else ("all" if len(best) == len(fams) else "proper")
                multi.append((repos[task_id], kind))
            for family, value in label["summary"]["shapley"].items():
                shapley_by_family[family].append(value)
    by_family = {}
    for family in sorted(set(families)):
        values = [v for v, f in zip(items, families) if f == family]
        by_family[family] = {"n": len(values), "mean_aev": float(np.mean(values)),
                             "harm_rate": float(np.mean([v <= 0 for v in values])),
                             "mean_shapley": float(np.mean(shapley_by_family[family]))
                             if shapley_by_family[family] else None}
    a, b = two_by_two[(True, True)], two_by_two[(True, False)]
    c, d = two_by_two[(False, True)], two_by_two[(False, False)]
    odds = ((a + 0.5) * (d + 0.5)) / ((b + 0.5) * (c + 0.5)) if sum(two_by_two.values()) else None
    return {
        "n_items": len(items),
        "harm_rate_H1a": _rate_ci(items, item_repos, lambda v: v <= 0, n_boot),
        "by_family": by_family,
        "n_checkpoints_with_subsets": len(summaries),
        # H1b as in P1: among checkpoints with >= 2 families, the best subset is a proper,
        # non-empty subset (delivering nothing being best is harm, not non-monotonicity).
        "non_monotone_H1b": {
            **_rate_ci([k for _, k in multi], [r for r, _ in multi],
                       lambda k: k == "proper", n_boot),
            "best_proper_subset": sum(k == "proper" for _, k in multi),
            "best_empty": sum(k == "empty" for _, k in multi),
            "best_all": sum(k == "all" for _, k in multi),
        },
        # Legacy quantity, all checkpoints: best subset is any strict subset (includes empty).
        "best_is_strict_subset_share": float(np.mean([s["non_monotone"] for s in summaries]))
        if summaries else None,
        "mean_interaction": float(np.mean([s["interaction"] for s in summaries]))
        if summaries else None,
        "discriminative_x_valuable_H5": {
            "disc_and_valuable": a, "disc_not_valuable": b, "nondisc_valuable": c,
            "nondisc_not_valuable": d, "odds_ratio_haldane": odds,
            # Two-sided Fisher exact test of independence (small cells).
            "fisher_p": float(fisher_exact([[a, b], [c, d]])[1]) if a + b + c + d else None,
        },
    }


def cross_actor(run: Path, other: Path) -> dict:
    """H1c: Spearman of single-item AEV on the same checkpoints and items, this actor vs.
    ``other``. ``veritas cross-label`` (run with the *other* actor's config, ``--source`` this
    run) writes ``other/cross_labels/<this study_id>/``; those are paired with this run's own
    labels. The reverse layout (``run/cross_labels/<other study_id>/`` vs. ``other``'s labels)
    is also accepted."""
    run_id = read_json(run / "config.json")["config"]["study_id"]
    other_id = read_json(other / "config.json")["config"]["study_id"]
    layouts = [(other / "cross_labels" / run_id, run / "labels"),
               (run / "cross_labels" / other_id, other / "labels")]
    scored_dir, own_dir = next(((s, o) for s, o in layouts if s.exists()), layouts[0])
    pairs = []
    for path in sorted(scored_dir.glob("*.json")) if scored_dir.exists() else []:
        own_path = own_dir / path.name
        if not own_path.exists():
            continue
        scored = {r["evidence_id"]: r["aev_single"] for r in read_json(path)["items"]}
        own = {r["evidence_id"]: r["aev_single"] for r in read_json(own_path)["items"]}
        for key, value in own.items():
            if value is not None and scored.get(key) is not None:
                pairs.append((value, scored[key]))
    rho = safe_spearman([p[0] for p in pairs], [p[1] for p in pairs])
    return {"n_pairs": len(pairs), "spearman": rho, "source": str(scored_dir),
            "points": [[float(a), float(b)] for a, b in pairs]}


def _f2p_fraction(grade: dict) -> float | None:
    """Share of the task's FAIL_TO_PASS tests that pass: a continuous repair outcome."""
    f2p = grade.get("fail_to_pass") or {}
    return float(np.mean([v == "PASSED" for v in f2p.values()])) if f2p else None


def rq2(run: Path, repos: dict[str, str], n_boot: int) -> dict:
    """H2: does AEV_LL agree with causal rollouts? Primary outcome: change in resolved rate vs
    the NONE arm at the same checkpoint. Secondary (pre-declared, more sensitive at small n):
    change in the FAIL_TO_PASS pass fraction. Intervals resample whole tasks, because the arms
    of one checkpoint share its NONE baseline."""
    all_rows = _rows(run / "validate.jsonl")
    terminations: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in all_rows:
        terminations[r["arm"]][r.get("termination", "unknown")] += 1
    rows = [r for r in all_rows if r["grade"]["status"] in ("resolved", "unresolved")]
    if not rows:
        return {"n_branches": 0, "terminations_by_arm": {}}
    plan = {c["key"]: c for c in read_json(run / "validate_plan.json")}
    outcome, f2p = defaultdict(list), defaultdict(list)
    by_seed = {}
    for r in rows:
        resolved = int(r["grade"]["status"] == "resolved")
        outcome[(r["checkpoint_key"], r["arm"])].append(resolved)
        frac = _f2p_fraction(r["grade"])
        if frac is not None:
            f2p[(r["checkpoint_key"], r["arm"])].append(frac)
        by_seed[(r["checkpoint_key"], r["arm"], r["seed"])] = resolved
    ll, ro, ro_f2p, ll_f2p, cl, cl_f2p = [], [], [], [], [], []
    points = []
    for key, candidate in plan.items():
        if (key, "NONE") not in outcome:
            continue
        base = np.mean(outcome[(key, "NONE")])
        base_f2p = np.mean(f2p[(key, "NONE")]) if f2p.get((key, "NONE")) else None
        label = read_json(run / "labels" / f"{key}.json")
        full = next((r["aev_ll"] for r in label["rows"]
                     if r["kind"] == "family_subset" and r["key"] == label["families"]), None)
        estimates = {"TOP": candidate["top"]["aev_single"],
                     "BOTTOM": candidate["bottom"]["aev_single"], "ALL": full}
        task = key.rsplit("__", 2)[0]
        for arm, value in estimates.items():
            if (key, arm) not in outcome or value is None:
                continue
            ll.append(value)
            ro.append(float(np.mean(outcome[(key, arm)]) - base))
            cl.append(task)
            point = {"checkpoint": key, "arm": arm, "aev_ll": float(value),
                     "d_resolved": ro[-1], "d_f2p": None}
            if base_f2p is not None and f2p.get((key, arm)):
                ll_f2p.append(value)
                ro_f2p.append(float(np.mean(f2p[(key, arm)]) - base_f2p))
                cl_f2p.append(task)
                point["d_f2p"] = ro_f2p[-1]
            points.append(point)

    def rho_ci(x, y, clusters):
        if safe_spearman(x, y) is None:
            return None
        x, y = np.asarray(x), np.asarray(y)
        lo, hi = cluster_bootstrap(clusters, lambda idx: safe_spearman(x[idx], y[idx]), n_boot)
        return None if np.isnan(lo) else [lo, hi]

    top, bottom, clusters = [], [], []
    for (key, arm, seed), value in by_seed.items():
        if arm == "TOP" and (key, "BOTTOM", seed) in by_seed:
            top.append(value)
            bottom.append(by_seed[(key, "BOTTOM", seed)])
            clusters.append(repos[key.rsplit("__", 2)[0]])
    return {
        "n_branches": len(rows), "n_pairs_ll_ro": len(ll),
        "n_checkpoints": len({c for c in plan if (c, "NONE") in outcome}),
        "spearman_ll_ro_H2": safe_spearman(ll, ro),
        "spearman_ll_ro_H2_ci95": rho_ci(ll, ro, cl),
        "share_ro_zero": float(np.mean(np.asarray(ro) == 0)) if ro else None,
        "spearman_ll_f2p": safe_spearman(ll_f2p, ro_f2p),
        "spearman_ll_f2p_ci95": rho_ci(ll_f2p, ro_f2p, cl_f2p),
        "n_pairs_ll_f2p": len(ll_f2p),
        "top_vs_bottom": paired_contrast(top, bottom, clusters, n_boot) if top else None,
        "terminations_by_arm": {a: dict(t) for a, t in terminations.items()},
        "points": points,
    }


def _confirm_table(run: Path) -> tuple[dict, dict, dict]:
    parents = _rows(run / "parents.jsonl")
    branches = _rows(run / "confirm.jsonl")
    outcome: dict[tuple, int] = {}
    credits: dict[tuple, float] = {}
    for b in branches:
        if b["grade"]["status"] in ("resolved", "unresolved"):
            block = (b["task_id"], b["checkpoint_key"].rsplit("__", 2)[1])
            outcome[(block, b["arm"])] = int(b["grade"]["status"] == "resolved")
            credits[(block, b["arm"])] = float(b["credits"])
    info = {}
    for p in parents:
        block = (p["task_id"], str(p["seed"]))
        info[block] = {"repo": p["repo"], "parent": p["parent_grade"]["status"],
                       "has_checkpoint": p["has_checkpoint"]}
    return outcome, credits, info


def rq4(run: Path, arms: list[str], primary: tuple[str, str], secondary: list,
        margin: float, n_boot: int) -> dict:
    outcome, credits, info = _confirm_table(run)
    if not info:
        return {"n_blocks": 0}

    def value(block, arm):
        if not info[block]["has_checkpoint"]:  # no treatment possible: every arm = parent
            status = info[block]["parent"]
            return (int(status == "resolved"), 0.0) if status in ("resolved", "unresolved") \
                else (None, None)
        return outcome.get((block, arm)), credits.get((block, arm))

    def contrast(a: str, b: str, cohort: str | None) -> dict:
        xa, xb, ca, cb, cl = [], [], [], [], []
        for block, meta in sorted(info.items()):
            if cohort == "recovery" and meta["parent"] != "unresolved":
                continue
            if cohort == "regression" and meta["parent"] != "resolved":
                continue
            va, cra = value(block, a)
            vb, crb = value(block, b)
            if va is None or vb is None:
                continue
            xa.append(va)
            xb.append(vb)
            ca.append(cra)
            cb.append(crb)
            cl.append(meta["repo"])
        if not xa:
            return {"n": 0}
        out = paired_contrast(xa, xb, cl, n_boot)
        if cohort is None:
            out["resolved_per_credit"] = ratio_contrast(xa, ca, xb, cb, cl, n_boot)
        return out

    per_arm = {}
    for arm in arms:
        known = [(b, v) for (b, a), v in outcome.items() if a == arm]
        per_arm[arm] = {
            "n": len(known), "resolved_rate": float(np.mean([v for _, v in known]))
            if known else None,
            "mean_credits": float(np.mean([credits[(b, arm)] for b, _ in known]))
            if known else None,
        }
    results = {}
    for a, b in [tuple(primary)] + [tuple(s) for s in secondary]:
        name = f"{a}-{b}"
        regression = contrast(a, b, "regression")
        results[name] = {"full": contrast(a, b, None), "recovery": contrast(a, b, "recovery"),
                         "regression_cohort": regression}
        if regression.get("n"):
            # A's regression rate minus B's = -(difference in resolved rates) on correct parents.
            lo, hi = regression["ci95"]
            results[name]["regression_noninferior"] = (
                None if not np.isfinite(lo) else bool(-lo <= margin)
            )
    secondary_p = {f"{a}-{b}": results[f"{a}-{b}"]["full"].get("mcnemar_p", 1.0)
                   for a, b in [tuple(s) for s in secondary] if results[f"{a}-{b}"]["full"].get("n")}
    primary_full = results[f"{primary[0]}-{primary[1]}"]["full"]
    disc = primary_full.get("discordance")
    return {
        "n_blocks": len(info),
        "blocks_without_checkpoint": sum(1 for m in info.values() if not m["has_checkpoint"]),
        "per_arm": per_arm, "contrasts": results, "holm_secondary": holm(secondary_p),
        "pairs_needed": {f"delta_{d}": mcnemar_pairs_needed(disc, d) if disc else None
                         for d in (0.05, 0.08)},
    }


def analyze(run: Path, cfg, other_runs: list[Path] | None = None) -> dict:
    split = read_json(run / "split.json")["tasks"]
    tasks = {r["instance_id"]: r["repo"] for r in read_jsonl(run / "tasks.jsonl")}
    n_boot = cfg.confirm.bootstrap_samples
    report = {
        "study_id": cfg.study_id,
        "split_counts": read_json(run / "split.json")["counts"],
        "RQ1": rq1(run, split, tasks, n_boot),
        "RQ1_cross_actor_H1c": {str(o): cross_actor(run, o) for o in (other_runs or [])},
        "RQ2": rq2(run, tasks, n_boot),
        "RQ3": read_json(run / "train" / "report.json")
        if (run / "train" / "report.json").exists() else None,
        "RQ4": rq4(run, cfg.confirm.arms, cfg.confirm.primary, cfg.confirm.secondary,
                   cfg.confirm.regression_margin, n_boot),
    }
    atomic_write_json(run / "analysis" / "report.json", report)
    atomic_write_text(run / "analysis" / "report.md", render_markdown(report))
    return report


def _fmt(value, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return "—" if not np.isfinite(value) else f"{value:.{digits}f}"
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return f"[{_fmt(value[0])}, {_fmt(value[1])}]"
    return str(value)


def render_markdown(report: dict) -> str:
    lines = [f"# VERITAS report: {report['study_id']}", "",
             f"Split (tasks): {report['split_counts']}", "", "## RQ1 Measurement", ""]
    r1 = report["RQ1"]
    harm = r1["harm_rate_H1a"]
    lines += [f"- Items labelled: {r1['n_items']}",
              f"- Harm rate (AEV ≤ 0): {_fmt(harm['rate'])} CI {_fmt(harm['ci95'])}",
              f"- Non-monotone (H1b; best = proper non-empty subset, >= 2 families): "
              f"{_fmt(r1['non_monotone_H1b']['rate'])} CI {_fmt(r1['non_monotone_H1b']['ci95'])} "
              f"of {r1['non_monotone_H1b']['n']} (best empty: "
              f"{r1['non_monotone_H1b']['best_empty']}, best all: "
              f"{r1['non_monotone_H1b']['best_all']})",
              f"- Mean interaction: {_fmt(r1['mean_interaction'])}", "",
              "| Family | n | mean AEV | harm rate | mean Shapley |", "|---|---|---|---|---|"]
    for family, row in r1["by_family"].items():
        lines.append(f"| {family} | {row['n']} | {_fmt(row['mean_aev'])} | "
                     f"{_fmt(row['harm_rate'])} | {_fmt(row['mean_shapley'])} |")
    lines += ["", f"Discriminative × valuable: {r1['discriminative_x_valuable_H5']}", ""]
    for other, result in report["RQ1_cross_actor_H1c"].items():
        lines.append(f"- Cross-actor Spearman vs {other}: {_fmt(result['spearman'])} "
                     f"(n={result['n_pairs']})")
    r2 = report["RQ2"]
    lines += ["", "## RQ2 Validity", "",
              f"- Branches: {r2.get('n_branches', 0)} on {r2.get('n_checkpoints', 0)} checkpoints; "
              f"Spearman(AEV_LL, ΔResolved): {_fmt(r2.get('spearman_ll_ro_H2'))} "
              f"CI {_fmt(r2.get('spearman_ll_ro_H2_ci95'))} "
              f"(share of zero ΔResolved: {_fmt(r2.get('share_ro_zero'))})",
              f"- Secondary: Spearman(AEV_LL, ΔF2P pass fraction): "
              f"{_fmt(r2.get('spearman_ll_f2p'))} CI {_fmt(r2.get('spearman_ll_f2p_ci95'))} "
              f"(n={r2.get('n_pairs_ll_f2p', 0)})",
              f"- Terminations by arm: {r2.get('terminations_by_arm', {})}"]
    if r2.get("top_vs_bottom"):
        t = r2["top_vs_bottom"]
        lines.append(f"- Top − bottom resolution: {_fmt(t['difference'])} CI {_fmt(t['ci95'])}, "
                     f"McNemar p={_fmt(t['mcnemar_p'])}")
    lines += ["", "## RQ3 Prediction", ""]
    if report["RQ3"]:
        lines += ["| model | features | AUROC | AUPRC | Spearman | pairwise | ECE raw | "
                  "ECE cal. (cross-fitted) |", "|---|---|---|---|---|---|---|---|"]
        for row in sorted(report["RQ3"]["cv"], key=lambda r: -r["auroc"]):
            lines.append(f"| {row['model']} | {row['feature_set']} | {_fmt(row['auroc'])} | "
                         f"{_fmt(row['auprc'])} | {_fmt(row['spearman_value'])} | "
                         f"{_fmt(row['pairwise_accuracy'])} | {_fmt(row.get('ece_raw'))} | "
                         f"{_fmt(row.get('ece_calibrated'))} |")
        lines.append(f"\nBaselines: {report['RQ3']['baselines']}")
    r4 = report["RQ4"]
    lines += ["", "## RQ4 Control", ""]
    if r4.get("n_blocks"):
        lines += ["| arm | n | resolved | mean credits |", "|---|---|---|---|"]
        for arm, row in r4["per_arm"].items():
            lines.append(f"| {arm} | {row['n']} | {_fmt(row['resolved_rate'])} | "
                         f"{_fmt(row['mean_credits'], 1)} |")
        lines += ["", "| contrast | cohort | n | diff | CI95 | McNemar p |", "|---|---|---|---|---|---|"]
        for name, result in r4["contrasts"].items():
            for cohort in ("full", "recovery", "regression_cohort"):
                c = result[cohort]
                if c.get("n"):
                    lines.append(f"| {name} | {cohort} | {c['n']} | {_fmt(c['difference'])} | "
                                 f"{_fmt(c['ci95'])} | {_fmt(c['mcnemar_p'])} |")
        lines += ["", f"Holm-adjusted secondary p-values: {r4['holm_secondary']}",
                  f"Pairs needed at observed discordance: {r4['pairs_needed']}"]
    else:
        lines.append("No confirmation results yet.")
    return "\n".join(lines) + "\n"
