"""Paper bundle: tables (Markdown + LaTeX), figures, and mechanical hypothesis verdicts, built
only from a finished run's artefacts (``analysis/report.json``, ``analysis/offline.json`` and the
run's ledgered JSONL files), so every number in the paper traces back to the run.

Verdicts follow the pre-registered thresholds of docs/ARCHITECTURE.md and use interval bounds,
never point estimates alone: a hypothesis is SUPPORTED only when its CI clears the threshold,
NOT SUPPORTED when the CI excludes it, and INCONCLUSIVE otherwise.

Run: python -m veritas.paper --config CFG [--other RUN ...]   (needs the ``paper`` extra)
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .config import load_config
from .util import atomic_write_text, read_json, read_jsonl

# Reference palette (dataviz skill, light mode); first three slots validate all-pairs.
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
NEUTRAL = "#9a9890"
H1A_THRESHOLD, H1C_THRESHOLD, H2_THRESHOLD = 0.30, 0.60, 0.30


def _f(x, nd=3) -> str:
    if x is None:
        return "–"
    if isinstance(x, (list, tuple)):
        return "[" + ", ".join(_f(v, nd) for v in x) + "]"
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


def _rows(path: Path) -> list[dict]:
    return list(read_jsonl(path)) if path.exists() else []


# --- verdicts ----------------------------------------------------------------------------------
def verdicts(report: dict, offline: dict) -> list[dict]:
    out = []
    h1a = report["RQ1"]["harm_rate_H1a"]
    lo = (h1a.get("ci95") or [None])[0]
    out.append({
        "id": "H1a", "claim": ">= 30% of evidence items have AEV <= 0",
        "estimate": h1a.get("rate"), "ci95": h1a.get("ci95"),
        "verdict": "SUPPORTED" if lo is not None and lo >= H1A_THRESHOLD else
        ("NOT SUPPORTED" if h1a.get("ci95") and h1a["ci95"][1] < H1A_THRESHOLD else "INCONCLUSIVE"),
    })
    obs = offline.get("rq1", {})
    if obs.get("harm_rate_observed") is not None:
        ci = obs.get("harm_rate_observed_ci95")
        out.append({
            "id": "H1a-observed", "claim": "same, restricted to tool-observed evidence (F1-F4)",
            "estimate": obs["harm_rate_observed"], "ci95": ci,
            "verdict": "SUPPORTED" if ci and ci[0] >= H1A_THRESHOLD else
            ("NOT SUPPORTED" if ci and ci[1] < H1A_THRESHOLD else "INCONCLUSIVE"),
        })
    h1b = report["RQ1"]["non_monotone_H1b"]
    out.append({
        "id": "H1b", "claim": "set value is non-monotone (best subset is a proper non-empty "
                              "subset of >= 2 families)",
        "estimate": h1b.get("rate"), "ci95": h1b.get("ci95"),
        "verdict": "SUPPORTED" if h1b.get("ci95") and h1b["ci95"][0] > 0 else "INCONCLUSIVE",
    })
    cross = offline.get("cross_actor") or {}
    for name, c in cross.items():
        ci = c.get("rho_ci95")
        out.append({
            "id": f"H1c ({name})", "claim": "cross-actor Spearman of item AEV < 0.6",
            "estimate": c.get("spearman_rho"), "ci95": ci,
            "verdict": "SUPPORTED" if ci and ci[1] < H1C_THRESHOLD else
            ("NOT SUPPORTED" if ci and ci[0] >= H1C_THRESHOLD else "INCONCLUSIVE"),
        })
    r2 = report.get("RQ2", {})
    for key, label in (("spearman_ll_ro_H2", "resolved"), ("spearman_ll_f2p", "F2P fraction")):
        ci = r2.get(f"{key}_ci95") if key != "spearman_ll_ro_H2" else r2.get(
            "spearman_ll_ro_H2_ci95")
        if r2.get("n_branches"):
            out.append({
                "id": f"H2 ({label})", "claim": "Spearman(AEV_LL, AEV_RO) >= 0.3",
                "estimate": r2.get(key), "ci95": ci,
                "verdict": "SUPPORTED" if ci and ci[0] >= H2_THRESHOLD else
                ("POSITIVE, below 0.3" if ci and ci[0] > 0 else
                 ("NOT SUPPORTED" if ci and ci[1] < H2_THRESHOLD else "INCONCLUSIVE")),
            })
    for name, c in (offline.get("rq3_contrasts") or {}).items():
        p = c.get("p_holm")
        out.append({
            "id": f"H3 ({name})", "claim": "probe AUROC exceeds the baseline (Holm-adjusted)",
            "estimate": c.get("delta_auroc"), "ci95": c.get("ci95"),
            "verdict": "SUPPORTED" if p is not None and p < 0.05 and c["delta_auroc"] > 0 else
            ("BASELINE BETTER" if p is not None and p < 0.05 else "INCONCLUSIVE"),
            "p_holm": p,
        })
    return out


# --- tables ------------------------------------------------------------------------------------
def _md(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_f(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def _tex(caption: str, label: str, header: list[str], rows: list[list]) -> str:
    esc = lambda t: str(t).replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")  # noqa: E731
    body = " \\\\\n".join(" & ".join(esc(_f(c)) for c in r) for r in rows)
    return (f"\\begin{{table}}[t]\n\\centering\\small\n\\caption{{{esc(caption)}}}\\label{{{label}}}\n"
            f"\\begin{{tabular}}{{l{'r' * (len(header) - 1)}}}\n\\toprule\n"
            f"{' & '.join(esc(h) for h in header)} \\\\\n\\midrule\n{body} \\\\\n"
            "\\bottomrule\n\\end{tabular}\n\\end{table}\n")


def tables(run: Path, cfg, report: dict, offline: dict) -> list[tuple[str, str, list, list]]:
    out = []
    collect = _rows(run / "collect.jsonl")
    gold = Counter(r["grade"]["status"] for r in _rows(run / "gold.jsonl"))
    term = Counter(r["termination"] for r in collect)
    resolved = sum(r["grade"]["status"] == "resolved" for r in collect)
    n_ckpt = len(list((run / "checkpoints").glob("*.json")))
    energy = sum(r.get("energy_wh") or 0 for r in collect)
    out.append(("Run summary", "tab:run", ["quantity", "value"], [
        ["actor", Path(cfg.server.model_path).name + f" ({cfg.server.quantization})"],
        ["gold-valid tasks / gold-checked", f"{gold.get('resolved', 0)} / {sum(gold.values())}"],
        ["rollouts (tasks)", f"{len(collect)} ({len({r['task_id'] for r in collect})})"],
        ["repositories", len({r['repo'] for r in collect})],
        ["checkpoints", n_ckpt],
        ["labelled items", report["RQ1"]["n_items"]],
        ["resolved rollouts", f"{resolved} ({resolved / max(1, len(collect)):.1%})"],
        ["terminations", ", ".join(f"{k} {v}" for k, v in term.most_common())],
        ["GPU energy, collection (Wh)", f"{energy:.0f}"],
    ]))
    r1, o1 = report["RQ1"], offline.get("rq1", {})
    rows = [["all items", r1["n_items"], r1["harm_rate_H1a"]["rate"], r1["harm_rate_H1a"]["ci95"]]]
    for tag in ("observed", "model_opinion"):
        if o1.get(f"harm_rate_{tag}") is not None:
            rows.append([f"{tag.replace('_', ' ')} (task CI)", o1[f"harm_rate_{tag}_n"],
                         o1[f"harm_rate_{tag}"], o1.get(f"harm_rate_{tag}_ci95")])
    for fam, v in r1["by_family"].items():
        rows.append([f"family {fam}", v["n"], v["harm_rate"], None])
    out.append(("RQ1: harm rate (share of items with AEV <= 0); repository-clustered 95% CI "
                "unless noted", "tab:rq1", ["population", "n", "harm rate", "95% CI"], rows))
    h1b = r1["non_monotone_H1b"]
    out.append(("RQ1: shape of set value over checkpoints with >= 2 families", "tab:h1b",
                ["best subset", "checkpoints"], [
                    ["proper non-empty subset (non-monotone, H1b)", h1b["best_proper_subset"]],
                    ["empty (all evidence harmful)", h1b["best_empty"]],
                    ["all families", h1b["best_all"]],
                    ["share non-monotone [95% CI]", f"{_f(h1b['rate'])} {_f(h1b['ci95'])}"],
                    ["architecture §4.3(c) index: best is any strict subset, incl. empty "
                     "(all labelled checkpoints)", r1.get("best_is_strict_subset_share")]]))
    d2 = r1.get("discriminative_x_valuable_H5") or {}
    if any(d2.get(k) for k in ("disc_and_valuable", "disc_not_valuable", "nondisc_valuable",
                               "nondisc_not_valuable")):
        out.append(("RQ1: bug-discriminative (BSG replay: outcome differs on buggy vs. gold "
                    "checkout) x actor-valuable (AEV > 0); observed-test items only", "tab:bsg",
                    ["", "valuable", "not valuable"], [
                        ["bug-discriminative", d2["disc_and_valuable"], d2["disc_not_valuable"]],
                        ["not discriminative", d2["nondisc_valuable"], d2["nondisc_not_valuable"]],
                        ["odds ratio (Haldane) / Fisher p",
                         d2.get("odds_ratio_haldane"), d2.get("fisher_p")]]))
    rq3 = offline.get("rq3", {})
    contrasts = offline.get("rq3_contrasts", {})
    repo_cv = offline.get("rq3_repository_cv", {})
    rows = []
    for name, v in sorted(rq3.items(), key=lambda kv: -kv[1]["auroc"]):
        c = contrasts.get(f"probe_full - {name}", {})
        rows.append([name, v["auroc"], v.get("auroc_ci95") or v.get("null_ci95"),
                     v.get("p_null"), v.get("pairwise_accuracy"),
                     (repo_cv.get(name) or {}).get("auroc"), c.get("delta_auroc"),
                     c.get("p_holm")])
    out.append(("RQ3: predicting harmful vs helpful items (AUROC, task-grouped CV; "
                "task-clustered 95% CI; p vs. random scoring; leave-one-repository-out AUROC; "
                "probe minus baseline with Holm-adjusted bootstrap p)", "tab:rq3",
                ["predictor", "AUROC", "95% CI", "p_null", "pairwise", "AUROC (LORO)",
                 "probe − this", "p_Holm"], rows))
    pol = offline.get("offline_policies", {})
    rows = [[k, v["mean_value"], v["ci95"], v["minus_ALL"], v["minus_ALL_ci95"],
             v.get("share_of_oracle"), v["harm_share"]]
            for k, v in pol.items() if not k.startswith("_")]
    out.append(("Offline exact policy evaluation (mean AEV_LL of the delivered subset; "
                "task-clustered 95% CI)", "tab:policy",
                ["policy", "value", "95% CI", "− ALL", "95% CI", "share of oracle",
                 "harm share"], rows))
    r2 = report.get("RQ2", {})
    if r2.get("n_branches"):
        tvb = r2.get("top_vs_bottom") or {}
        out.append(("RQ2: agreement of AEV_LL with branched rollouts", "tab:rq2",
                    ["quantity", "value"], [
                        ["branches / checkpoints", f"{r2['n_branches']} / {r2.get('n_checkpoints')}"],
                        ["Spearman(AEV_LL, ΔResolved) [95% CI]",
                         f"{_f(r2.get('spearman_ll_ro_H2'))} {_f(r2.get('spearman_ll_ro_H2_ci95'))}"],
                        ["share of ΔResolved = 0", r2.get("share_ro_zero")],
                        ["Spearman(AEV_LL, ΔF2P) [95% CI]",
                         f"{_f(r2.get('spearman_ll_f2p'))} {_f(r2.get('spearman_ll_f2p_ci95'))}"],
                        ["TOP − BOTTOM resolved [95% CI], McNemar p",
                         f"{_f(tvb.get('difference'))} {_f(tvb.get('ci95'))}, "
                         f"{_f(tvb.get('mcnemar_p'))}"],
                        ["terminations by arm", json.dumps(r2.get("terminations_by_arm"))]]))
    cross = offline.get("cross_actor") or {}
    if cross:
        out.append(("H1c: cross-actor agreement of item AEV on identical checkpoints", "tab:h1c",
                    ["other actor", "items", "Spearman", "95% CI", "sign agreement",
                     "harm rate (other)"],
                    [[k, v["n_items"], v["spearman_rho"], v.get("rho_ci95"),
                      v.get("sign_agreement"), v.get("harm_rate_other")]
                     for k, v in cross.items()]))
    mem = offline.get("memorization") or {}
    if mem:
        out.append(("Contamination control: results on the low-memorization half of tasks "
                    "(log p(gold edit | issue withheld) at or below the median)", "tab:mem",
                    ["quantity", "value"], [[k, v] for k, v in mem.items()]))
    return out


# --- figures -----------------------------------------------------------------------------------
def _style(plt):
    plt.rcParams.update({
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2,
        "ytick.color": INK2, "text.color": INK, "axes.grid": True, "grid.color": GRID,
        "grid.linewidth": 0.6, "axes.spines.top": False, "axes.spines.right": False,
        "font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold", "legend.frameon": False,
    })


def _interval_plot(plt, path: Path, labels, est, ci, title, xlabel, ref=None, ref_label=None,
                   band=None, highlight=None):
    fig, ax = plt.subplots(figsize=(5.2, 0.32 * len(labels) + 1.2))
    ys = list(range(len(labels)))[::-1]
    if band:
        ax.axvspan(band[0], band[1], color=GRID, alpha=0.6, lw=0, label="random scoring, 95%")
    if ref is not None:
        ax.axvline(ref, color=INK2, lw=1, ls="--", label=ref_label)
    for y, lab, e, c in zip(ys, labels, est, ci):
        color = BLUE if highlight and lab in highlight else NEUTRAL
        if c:
            ax.plot(c, [y, y], color=color, lw=2, solid_capstyle="round")
        ax.plot([e], [y], "o", color=color, ms=6, mec=SURFACE, mew=1.5, zorder=3)
    ax.set_yticks(ys, labels)
    ax.set_xlabel(xlabel)
    ax.set_title(title, loc="left")
    if ref is not None or band:
        ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    for ext in ("pdf", "png"):
        fig.savefig(path.with_suffix(f".{ext}"), dpi=200)
    plt.close(fig)


def figures(out: Path, report: dict, offline: dict) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _style(plt)
    made = []
    fam = report["RQ1"]["by_family"]
    if fam:
        labels = [f"{k} (n={v['n']})" for k, v in fam.items()]
        _interval_plot(plt, out / "fig1_harm_by_family", labels,
                       [v["harm_rate"] for v in fam.values()], [None] * len(fam),
                       "Share of evidence items that lower p(correct fix)", "harm rate (AEV ≤ 0)",
                       ref=H1A_THRESHOLD, ref_label="H1a threshold 0.30")
        made.append("fig1_harm_by_family")
    rq3 = offline.get("rq3", {})
    if rq3:
        items = sorted((k for k in rq3 if k != "random"), key=lambda k: rq3[k]["auroc"])[::-1]
        _interval_plot(plt, out / "fig2_auroc", items, [rq3[k]["auroc"] for k in items],
                       [rq3[k].get("auroc_ci95") for k in items],
                       "Predicting harmful vs. helpful evidence", "AUROC (task-clustered 95% CI)",
                       ref=0.5, ref_label="chance", band=(rq3.get("random") or {}).get("null_ci95"),
                       highlight={"probe_full", "probe_hidden", "probe_no_state"})
        made.append("fig2_auroc")
    pol = {k: v for k, v in (offline.get("offline_policies") or {}).items()
           if not k.startswith("_")}
    if pol:
        names = list(pol)
        _interval_plot(plt, out / "fig3_policies", names, [pol[k]["mean_value"] for k in names],
                       [pol[k]["ci95"] for k in names],
                       "Value of the delivered evidence subset", "mean AEV_LL (95% CI)",
                       ref=0.0, ref_label="deliver nothing",
                       highlight={k for k in names if "probe_full" in k})
        made.append("fig3_policies")
    pts = (report.get("RQ2") or {}).get("points") or []
    if pts:
        fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharex=True)
        for ax, key, ylabel in ((axes[0], "d_resolved", "Δ resolved rate vs. NONE"),
                                (axes[1], "d_f2p", "Δ FAIL_TO_PASS pass fraction")):
            for arm, color, marker in (("TOP", BLUE, "o"), ("BOTTOM", ORANGE, "s"),
                                       ("ALL", AQUA, "^")):
                xs = [p["aev_ll"] for p in pts if p["arm"] == arm and p[key] is not None]
                ys = [p[key] for p in pts if p["arm"] == arm and p[key] is not None]
                ax.scatter(xs, ys, s=28, c=color, marker=marker, edgecolors=SURFACE,
                           linewidths=1.2, label=arm, zorder=3)
            ax.axhline(0, color=INK2, lw=0.8)
            ax.axvline(0, color=INK2, lw=0.8)
            ax.set_xlabel("AEV_LL (likelihood estimate)")
            ax.set_ylabel(ylabel)
        axes[0].legend(title="arm", fontsize=8)
        fig.suptitle("RQ2: likelihood estimate vs. branched rollouts", x=0.01, ha="left",
                     fontweight="bold", fontsize=10)
        fig.tight_layout()
        for ext in ("pdf", "png"):
            fig.savefig(out / f"fig4_rq2.{ext}", dpi=200)
        plt.close(fig)
        made.append("fig4_rq2")
    for c in (report.get("RQ1_cross_actor_H1c") or {}).values():
        p = c.get("points") or []
        if not p:
            continue
        fig, ax = plt.subplots(figsize=(3.6, 3.4))
        ax.scatter([a for a, _ in p], [b for _, b in p], s=14, c=BLUE, edgecolors=SURFACE,
                   linewidths=0.8, zorder=3)
        ax.axhline(0, color=INK2, lw=0.8)
        ax.axvline(0, color=INK2, lw=0.8)
        ax.set_xlabel("item AEV, actor 1")
        ax.set_ylabel("item AEV, actor 2 (same item, same state)")
        ax.set_title(f"H1c: Spearman {_f(c.get('spearman'), 2)} (n={c['n_pairs']})", loc="left")
        fig.tight_layout()
        for ext in ("pdf", "png"):
            fig.savefig(out / f"fig5_h1c.{ext}", dpi=200)
        plt.close(fig)
        made.append("fig5_h1c")
        break
    return made


def build(run: Path, cfg) -> dict:
    report = read_json(run / "analysis" / "report.json")
    offline_path = run / "analysis" / "offline.json"
    offline = read_json(offline_path) if offline_path.exists() else {}
    out = run / "analysis" / "paper"
    out.mkdir(parents=True, exist_ok=True)
    tabs = tables(run, cfg, report, offline)
    md = ["# VERITAS results (generated; do not edit by hand)", ""]
    tex = []
    for caption, label, header, rows in tabs:
        md += [f"## {caption}", "", _md(header, rows), ""]
        tex.append(_tex(caption, label, header, rows))
    vs = verdicts(report, offline)
    vmd = ["# Hypothesis verdicts (mechanical, from CIs; thresholds from docs/ARCHITECTURE.md)",
           "", _md(["hypothesis", "claim", "estimate", "95% CI", "verdict"],
                   [[v["id"], v["claim"], v["estimate"], v["ci95"], v["verdict"]] for v in vs])]
    atomic_write_text(out / "tables.md", "\n".join(md) + "\n")
    atomic_write_text(out / "tables.tex", "\n".join(tex))
    atomic_write_text(out / "verdicts.md", "\n".join(vmd) + "\n")
    try:
        made = figures(out, report, offline)
    except ImportError:
        made = []
    return {"tables": len(tabs), "verdicts": vs, "figures": made, "dir": str(out)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="veritas.paper")
    parser.add_argument("--config", required=True)
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    result = build(cfg.run_dir, cfg)
    print(json.dumps({k: v for k, v in result.items() if k != "verdicts"}, indent=2))
    for v in result["verdicts"]:
        print(f"{v['id']:<40} {v['verdict']:<20} {_f(v['estimate'])} {_f(v['ci95'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def _pretty(name: str) -> str:
    return (name.replace("~", " vs ").replace("actor1", "A1").replace("actor2", "A2")
            .replace("actor3", "A3").replace(":standard", " (re-run)").replace(":edit_", " edit-")
            .replace("placebo_crosstask", "cross-task placebo")
            .replace("placebo_length", "length placebo").replace(":", " "))


def extended_tables(rep: dict) -> str:
    """LaTeX tables for ``veritas.extended`` results (all numbers from extended.json)."""
    out = []
    dist = rep.get("distributions") or {}
    rows = []
    for name in ("actor1", "actor2", "actor3", "actor1:standard:edit_changed",
                 "actor3:standard:edit_changed"):
        d = dist.get(name)
        if not d:
            continue
        for r in d["thresholds"]:
            if r["tau"] in (0.0, 0.02, 0.05):
                rows.append([_pretty(name), d["n"], r["tau"], r["harm"], r["harm_ci95"], r["help"],
                             r["help_ci95"], r["ratio"]])
    if rows:
        out.append(_tex("Share of items that lower (harmful) or raise (helpful) the reference "
                        "likelihood by more than tau, per actor; repository-clustered 95% CIs.",
                        "tab:thresholds", ["measurement", "n", "$\tau$", "harmful", "95% CI",
                                           "helpful", "95% CI", "harm:help"], rows))
    agree = []
    for group in ("reliability", "cross_actor"):
        for k, r in (rep.get(group) or {}).items():
            if r:
                agree.append([("within: " if group == "reliability" else "between: ") + _pretty(k),
                              r["n"], r["spearman"], r["spearman_ci95"], r["sign_agreement"],
                              r["noise_sd"]])
    if agree:
        out.append(_tex("Within-actor reliability (same actor, meaning-preserving re-render or "
                        "re-run) and cross-actor agreement of single-item AEV on identical "
                        "checkpoints; task-clustered 95% CIs.", "tab:reliability",
                        ["comparison", "n", "Spearman", "95% CI", "sign agr.", "noise SD"], agree))
    pl = [[_pretty(k), r["n"], r["harm_real"], r["harm_placebo"], r["spearman_real_placebo"],
           r["spearman_ci95"], r["content_effect_mean"], r["content_effect_ci95"]]
          for k, r in (rep.get("placebo") or {}).items()]
    if pl:
        out.append(_tex("Placebo controls: each real item vs. its placebo at the same checkpoint "
                        "(content effect = real minus placebo AEV).", "tab:placebo",
                        ["placebo", "n", "harm real", "harm placebo", "rho(real, placebo)",
                         "95% CI", "content effect", "95% CI"], pl))
    r2 = rep.get("rq2_extended") or {}
    rr = [[k.replace("_", " "), r["n"], r.get("spearman"), r.get("ci95"), r.get("ci90"),
           r.get("equivalent_within_margin"), r.get("share_zero")]
          for k, r in r2.items() if isinstance(r, dict) and "n" in r]
    if rr:
        out.append(_tex("RQ2 as a bounded null: Spearman of AEV with the rollout outcome, with "
                        "90% CIs for an equivalence test at the pre-registered margin of 0.3, "
                        "and sensitivity analyses.", "tab:rq2ext",
                        ["analysis", "n", "Spearman", "95% CI", "90% CI", "within +-0.3",
                         "share zero"], rr))
    st = [[k.replace("_", " "), str(r["table"]), r["p"], r["p_holm"]]
          for k, r in (rep.get("secondary_tests") or {}).items()]
    if st:
        out.append(_tex("Secondary (exploratory) RQ1 tests, Fisher exact, Holm-adjusted across "
                        "the family.", "tab:secondary", ["test", "2x2 table", "p", "p Holm"], st))
    lc = [[r["features"], r["n_tasks"], r["auroc_mean"], r["auroc_sd"]]
          for r in rep.get("learning_curve") or []]
    if lc:
        out.append(_tex("Probe learning curve: task-grouped CV AUROC vs. number of training "
                        "tasks (logistic; mean and SD over 3 subsamples).", "tab:curve",
                        ["features", "tasks", "AUROC", "SD"], lc))
    return "\n".join(out)
