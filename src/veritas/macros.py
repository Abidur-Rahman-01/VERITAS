"""LaTeX macros for every number the manuscript quotes, generated from run artefacts.

    python -m veritas.macros --config CONFIG [--out paper/generated/numbers.tex]

Reads ``analysis/report.json``, ``analysis/offline.json``, ``analysis/extended.json`` and the run's
JSONL files. A value that is not available yet renders as a bold ``??`` so a stale or incomplete
build is visible in the PDF. Each macro is preceded by a comment naming its source key.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from .config import load_config
from .util import read_json


def _get(d, *path):
    for p in path:
        if d is None:
            return None
        if isinstance(d, dict):
            d = d.get(p)
        elif isinstance(d, (list, tuple)) and isinstance(p, int) and -len(d) <= p < len(d):
            d = d[p]
        else:
            return None
    return d


def num(x, nd=3, pct=False, signed=False):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return r"\textbf{??}"
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, int):
        return f"{x:,}".replace(",", "{,}")
    v = 100 * x if pct else x
    s = f"{v:+.{nd}f}" if signed else f"{v:.{nd}f}"
    s = s.replace("-", "$-$") if not s.startswith("+") else s
    return s + (r"\%" if pct else "")


def ci(pair, nd=3, pct=False):
    if not pair or len(pair) != 2 or any(v is None for v in pair):
        return r"\textbf{??}"
    return f"[{num(pair[0], nd, pct)}, {num(pair[1], nd, pct)}]"


def _threshold(ext, name, tau):
    rows = _get(ext, "distributions", name, "thresholds") or []
    return next((r for r in rows if abs(r["tau"] - tau) < 1e-12), None)


def build(run: Path) -> list[tuple[str, str, str]]:
    an = run / "analysis"
    rep = read_json(an / "report.json") if (an / "report.json").exists() else {}
    off = read_json(an / "offline.json") if (an / "offline.json").exists() else {}
    ext = read_json(an / "extended.json") if (an / "extended.json").exists() else {}
    collect = [json.loads(x) for x in (run / "collect.jsonl").read_text().splitlines() if x.strip()]
    split = read_json(run / "split.json")
    gold = [json.loads(x) for x in (run / "gold.jsonl").read_text().splitlines() if x.strip()]
    gold_latest = {}
    for g in gold:
        gold_latest[g["task_id"]] = g["grade"]["status"]
    tasks_collected = {r["task_id"] for r in collect}
    repos = {r.get("repo") for r in collect if r.get("repo")}
    m: list[tuple[str, str, str]] = []

    def add(name, value, src):
        m.append((name, value, src))

    # --- sample --------------------------------------------------------------------------------
    add("vTasksAll", num(len(gold_latest)), "gold.jsonl tasks graded")
    add("vTasksGold", num(sum(s == "resolved" for s in gold_latest.values())), "gold resolved")
    add("vRollouts", num(len(collect)), "collect.jsonl rows")
    add("vTasksCollected", num(len(tasks_collected)), "collect.jsonl tasks")
    add("vRepos", num(len(repos)), "collect.jsonl repos")
    resolved = sum(r["grade"]["status"] == "resolved" for r in collect)
    add("vResolved", num(resolved), "collect resolved")
    add("vResolvedRate", num(resolved / len(collect) if collect else None, 1, pct=True),
        "collect resolve rate")
    terms = {}
    for r in collect:
        terms[r.get("termination", "?")] = terms.get(r.get("termination", "?"), 0) + 1
    for k, key in (("CreditCap", "credit_cap"), ("MaxSteps", "max_steps"),
                   ("FormatErrors", "format_errors"), ("Finished", "finished"),
                   ("ContextExceeded", "context_exceeded")):
        add(f"vTerm{k}", num(terms.get(key, 0)), f"collect termination {key}")
    add("vFormatErrorShare", num(terms.get("format_errors", 0) / len(collect) if collect else None,
                                 1, pct=True), "collect format_errors share")
    exported = len(list((run / "checkpoints").glob("*.json"))) if (run / "checkpoints").exists() else None
    labelled = len(list((run / "labels").glob("*.json"))) if (run / "labels").exists() else None
    add("vCheckpointsExported", num(exported), "checkpoints/*.json")
    add("vCheckpointsLabelled", num(labelled), "labels/*.json")
    add("vCheckpointsUnlabelled", num(exported - labelled if exported is not None
                                      and labelled is not None else None), "exported - labelled")
    add("vCheckpoints", num(_get(rep, "RQ1", "n_checkpoints_with_subsets")),
        "report RQ1.n_checkpoints_with_subsets")
    add("vItems", num(_get(rep, "RQ1", "n_items")), "report RQ1.n_items")
    add("vSplitTrain", num(_get(split, "counts", "train")), "split counts")

    # --- RQ1 -----------------------------------------------------------------------------------
    h1a = _get(rep, "RQ1", "harm_rate_H1a")
    add("vHarm", num(_get(h1a, "rate"), 1, pct=True), "RQ1.harm_rate_H1a.rate")
    add("vHarmCI", ci(_get(h1a, "ci95"), 1, pct=True), "RQ1.harm_rate_H1a.ci95")
    nm = _get(rep, "RQ1", "non_monotone_H1b")
    add("vNonMono", num(_get(nm, "rate"), 1, pct=True), "H1b rate")
    add("vNonMonoCI", ci(_get(nm, "ci95"), 1, pct=True), "H1b ci")
    add("vMultiCkpt", num(_get(nm, "n")), "H1b n")
    for k in ("best_proper_subset", "best_empty", "best_all"):
        add("vBest" + "".join(w.capitalize() for w in k.split("_")[1:]), num(_get(nm, k)), f"H1b {k}")
    add("vBestEmptyShare", num(_get(nm, "best_empty") / _get(nm, "n") if _get(nm, "n") else None,
                               0, pct=True), "best_empty / n")
    add("vBestAllShare", num(_get(nm, "best_all") / _get(nm, "n") if _get(nm, "n") else None,
                             0, pct=True), "best_all / n")
    add("vInteraction", num(_get(rep, "RQ1", "mean_interaction"), 3), "RQ1.mean_interaction")
    fam = _get(rep, "RQ1", "by_family") or {}
    words = {"F1": "FOne", "F2": "FTwo", "F3": "FThree", "F4": "FFour", "F5": "FFive",
             "F6": "FSix"}
    for f, w in words.items():
        add(f"vN{w}", num(_get(fam, f, "n")), f"by_family.{f}.n")
        add(f"vHarm{w}", num(_get(fam, f, "harm_rate"), 0, pct=True), f"by_family.{f}.harm_rate")
        add(f"vMean{w}", num(_get(fam, f, "mean_aev"), 3), f"by_family.{f}.mean_aev")
    bsg = _get(rep, "RQ1", "discriminative_x_valuable_H5") or {}
    add("vBsgDiscVal", num(bsg.get("disc_and_valuable")), "BSG a")
    add("vBsgDisc", num((bsg.get("disc_and_valuable") or 0) + (bsg.get("disc_not_valuable") or 0)
                        if bsg else None), "BSG a+b")
    add("vBsgNondiscVal", num(bsg.get("nondisc_valuable")), "BSG c")
    add("vBsgNondisc", num((bsg.get("nondisc_valuable") or 0) + (bsg.get("nondisc_not_valuable")
                                                                  or 0) if bsg else None), "BSG c+d")
    add("vBsgP", num(bsg.get("fisher_p"), 3), "BSG fisher p")
    sec = _get(ext, "secondary_tests") or {}
    add("vBsgPHolm", num(_get(sec, "bug_discriminative_x_valuable", "p_holm"), 3), "ext secondary")
    add("vMemPHolm", num(_get(sec, "low_vs_high_memorization_harm", "p_holm"), 3), "ext secondary")
    mt = _get(sec, "low_vs_high_memorization_harm", "table")
    add("vHarmLowMem", num(mt[0][0] / sum(mt[0]) if mt else None, 0, pct=True), "low-mem harm")
    add("vHarmHighMem", num(mt[1][0] / sum(mt[1]) if mt else None, 0, pct=True), "high-mem harm")
    add("vObsPHolm", num(_get(sec, "observed_vs_opinion_harm", "p_holm"), 3), "ext secondary")

    # thresholds per actor
    for actor, tag in (("actor1", "A"), ("actor2", "B"), ("actor3", "C")):
        d = _get(ext, "distributions", actor)
        add(f"vMedian{tag}", num(_get(d, "median"), 3), f"ext {actor} median")
        add(f"vN{tag}", num(_get(d, "n")), f"ext {actor} n")
        for tau, ttag in ((0.0, "Zero"), (0.02, "Two"), (0.05, "Five")):
            r = _threshold(ext, actor, tau)
            add(f"vHarm{tag}{ttag}", num(_get(r, "harm"), 1, pct=True), f"{actor} tau={tau} harm")
            add(f"vHelp{tag}{ttag}", num(_get(r, "help"), 1, pct=True), f"{actor} tau={tau} help")
            add(f"vRatio{tag}{ttag}", num(_get(r, "ratio"), 2), f"{actor} tau={tau} ratio")
            add(f"vRatio{tag}{ttag}CI", ci(_get(r, "ratio_ci95"), 2), f"{actor} ratio ci")
    nf = _get(ext, "noise_floor")
    add("vNoiseSD", num(_get(nf, "noise_sd"), 4), "noise_floor.noise_sd")
    add("vTauStar", num(_get(nf, "tau_star"), 3), "noise_floor.tau_star")
    add("vHarmBeyond", num(_get(nf, "harm_beyond"), 1, pct=True), "noise_floor.harm_beyond")
    add("vHelpBeyond", num(_get(nf, "help_beyond"), 1, pct=True), "noise_floor.help_beyond")

    # --- reliability / cross-actor ------------------------------------------------------------
    def agree(prefix, res, src):
        add(f"{prefix}", num(_get(res, "spearman"), 2), f"{src} spearman")
        add(f"{prefix}CI", ci(_get(res, "spearman_ci95"), 2), f"{src} ci")
        add(f"{prefix}N", num(_get(res, "n")), f"{src} n")
        add(f"{prefix}Sign", num(_get(res, "sign_agreement"), 0, pct=True), f"{src} sign")
    rel = _get(ext, "reliability") or {}
    agree("vRelRetest", rel.get("actor1:standard"), "reliability actor1:standard")
    agree("vRelFormat", rel.get("actor1:format"), "reliability actor1:format")
    agree("vRelPara", rel.get("actor1:paraphrase"), "reliability actor1:paraphrase")
    agree("vRelFormatC", rel.get("actor3:format"), "reliability actor3:format")
    xa = _get(ext, "cross_actor") or {}
    agree("vXAB", xa.get("actor1~actor2"), "cross actor1~actor2")
    agree("vXAC", xa.get("actor1~actor3"), "cross actor1~actor3")
    agree("vXBC", xa.get("actor2~actor3"), "cross actor2~actor3")
    if not xa.get("actor1~actor2"):  # fall back to the main report (pre-extension)
        c = _get(off, "cross_actor") or {}
        first = next(iter(c.values()), None)
        add("vXAB", num(_get(first, "spearman_rho"), 2), "offline cross_actor")
        add("vXABCI", ci(_get(first, "rho_ci95"), 2), "offline cross_actor ci")
        add("vXABN", num(_get(first, "n_items")), "offline cross_actor n")
    dis = _get(ext, "cross_actor_disattenuated") or {}
    add("vXACDis", num(dis.get("actor1~actor3"), 2), "disattenuated a1~a3")
    paras = _get(ext, "variants", "actor1:paraphrase") or {}
    add("vParaExcluded", num(paras.get("excluded")), "paraphrase excluded")
    add("vParaTotal", num(paras.get("items")), "paraphrase items")

    # --- placebo --------------------------------------------------------------------------------
    for key, tag in (("actor1:placebo_crosstask", "X"), ("actor1:placebo_length", "L")):
        p = _get(ext, "placebo", key)
        add(f"vPl{tag}Harm", num(_get(p, "harm_placebo"), 1, pct=True), f"{key} harm")
        add(f"vPl{tag}HarmCI", ci(_get(p, "harm_placebo_ci95"), 1, pct=True), f"{key} harm ci")
        add(f"vPl{tag}Rho", num(_get(p, "spearman_real_placebo"), 2), f"{key} rho")
        add(f"vPl{tag}RhoCI", ci(_get(p, "spearman_ci95"), 2), f"{key} rho ci")
        add(f"vPl{tag}Content", num(_get(p, "content_effect_mean"), 4), f"{key} content")
        add(f"vPl{tag}ContentCI", ci(_get(p, "content_effect_ci95"), 4), f"{key} content ci")
        add(f"vPl{tag}Above", num(_get(p, "share_real_above_placebo"), 0, pct=True), f"{key} above")

    # --- edit-token -----------------------------------------------------------------------------
    et = _get(ext, "edit_token") or {}
    for f, tag in (("changed", "Ch"), ("new", "New")):
        add(f"vEdit{tag}VsFull", num(_get(et, f"actor1:standard:edit_{f}", "vs_full_turn",
                                          "spearman"), 2), f"edit {f} vs full")
        r = _threshold(ext, f"actor1:standard:edit_{f}", 0.0)
        add(f"vEdit{tag}Harm", num(_get(r, "harm"), 1, pct=True), f"edit {f} harm")
        agree(f"vEdit{tag}XAC", et.get(f"actor1~actor3:edit_{f}"), f"edit {f} a1~a3")

    # --- RQ2 ------------------------------------------------------------------------------------
    r2 = _get(rep, "RQ2") or {}
    add("vBranches", num(r2.get("n_branches")), "RQ2 n_branches")
    add("vValCkpt", num(r2.get("n_checkpoints")), "RQ2 n_checkpoints")
    add("vHtwo", num(r2.get("spearman_ll_ro_H2"), 3), "RQ2 spearman")
    add("vHtwoCI", ci(r2.get("spearman_ll_ro_H2_ci95"), 2), "RQ2 ci")
    add("vHtwoN", num(r2.get("n_pairs_ll_ro")), "RQ2 pairs")
    add("vHtwoZero", num(r2.get("share_ro_zero"), 0, pct=True), "RQ2 share zero")
    add("vFtwoP", num(r2.get("spearman_ll_f2p"), 3), "RQ2 f2p")
    add("vFtwoPCI", ci(r2.get("spearman_ll_f2p_ci95"), 2), "RQ2 f2p ci")
    tb = r2.get("top_vs_bottom") or {}
    add("vTopRate", num(tb.get("rate_a"), 1, pct=True), "top rate")
    add("vBottomRate", num(tb.get("rate_b"), 1, pct=True), "bottom rate")
    add("vTopBottomP", num(tb.get("mcnemar_p"), 2), "mcnemar p")
    r2x = _get(ext, "rq2_extended") or {}
    add("vHtwoCININETY", ci(_get(r2x, "primary", "ci90"), 2), "rq2_extended primary ci90")
    add("vHtwoNoCap", num(_get(r2x, "no_credit_cap", "spearman"), 2), "no cap rho")
    add("vHtwoNoCapCI", ci(_get(r2x, "no_credit_cap", "ci95"), 2), "no cap ci")
    add("vHtwoNoCapN", num(_get(r2x, "no_credit_cap", "n")), "no cap n")
    add("vHtwoNonzero", num(_get(r2x, "nonzero_delta", "spearman"), 2), "nonzero rho")
    add("vHtwoNonzeroN", num(_get(r2x, "nonzero_delta", "n")), "nonzero n")
    add("vHtwoNonzeroCI", ci(_get(r2x, "nonzero_delta", "ci95"), 2), "nonzero ci")
    add("vHtwoGold", num(_get(r2x, "edit_touches_gold_file", "spearman"), 2), "gold-file rho")
    add("vHtwoGoldN", num(_get(r2x, "edit_touches_gold_file", "n")), "gold-file n")
    add("vHtwoOffGold", num(_get(r2x, "edit_misses_gold_files", "spearman"), 2), "off-gold rho")
    add("vHtwoOffGoldN", num(_get(r2x, "edit_misses_gold_files", "n")), "off-gold n")
    add("vHtwoEdit", num(_get(r2x, "edit:changed", "spearman"), 2), "edit changed rho")
    add("vHtwoEditCI", ci(_get(r2x, "edit:changed", "ci95"), 2), "edit changed ci")
    add("vHtwoEditN", num(_get(r2x, "edit:changed", "n")), "edit changed n")
    add("vHtwoTB", num(_get(r2x, "standard_top_bottom_only", "spearman"), 2), "top/bottom rho")

    # --- RQ3 ------------------------------------------------------------------------------------
    r3 = _get(off, "rq3") or {}
    for key, tag in (("probe_full", "Probe"), ("probe_hidden", "ProbeHidden"),
                     ("no_hidden", "NoHidden"), ("maniple_style", "Maniple"),
                     ("self_judge", "SelfJudge"), ("sherloc_verifier", "Sherloc"),
                     ("agentstop_logprob", "AgentStop"), ("length_only", "Length"),
                     ("item_only", "ItemOnly")):
        add(f"vAuc{tag}", num(_get(r3, key, "auroc"), 3), f"offline rq3 {key}")
        add(f"vAuc{tag}CI", ci(_get(r3, key, "auroc_ci95"), 2), f"offline rq3 {key} ci")
    add("vAucProbeP", num(_get(r3, "probe_full", "p_null"), 3), "probe p_null")
    lo = _get(off, "rq3_repository_cv", "probe_full", "auroc")
    add("vAucProbeLoro", num(lo, 3), "LORO probe")
    pol = _get(off, "offline_policies") or {}
    for key, tag in (("ALL", "All"), ("NONE", "None"), ("ORACLE", "Oracle"),
                     ("GATE[probe_full]", "Gate"), ("RANDOM_SAME_SIZE[probe_full]", "Random"),
                     ("GATE[maniple_style]", "GateManiple")):
        add(f"vPol{tag}", num(_get(pol, key, "mean_value"), 3), f"policy {key}")
        add(f"vPol{tag}CI", ci(_get(pol, key, "ci95"), 3), f"policy {key} ci")
    add("vNoneMinusAllCI", ci(_get(pol, "NONE", "minus_ALL_ci95"), 3), "NONE - ALL ci")
    lc = _get(ext, "learning_curve") or []
    full = [r["auroc_mean"] for r in lc if r["features"] == "full" and r["auroc_mean"] is not None]
    add("vCurveMin", num(min(full) if full else None, 2), "learning curve min")
    add("vCurveMax", num(max(full) if full else None, 2), "learning curve max")
    mem = _get(off, "memorization") or {}
    add("vLowMemHarm", num(mem.get("low_mem_harm_rate"), 1, pct=True), "memorization low harm")
    return m


def render(macros) -> str:
    lines = ["% Generated by `python -m veritas.macros`; do not edit by hand."]
    for name, value, src in macros:
        lines.append(f"% {src}")
        lines.append(f"\\newcommand{{\\{name}}}{{{value}}}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--prefix", default="v",
                    help="macro prefix (letters only), e.g. s for a second dataset")
    ap.add_argument("--blank", action="store_true",
                    help="emit every macro as a pending placeholder (results not available yet)")
    args = ap.parse_args(argv)
    if not args.prefix.isalpha():
        raise SystemExit("--prefix must be letters only")
    cfg = load_config(args.config)
    macros = build(cfg.run_dir)
    # macro names must be letters only and unique (LaTeX)
    seen = {}
    for name, value, src in macros:
        assert name.isalpha(), name
        seen[args.prefix + name[1:]] = (r"\textbf{??}" if args.blank else value, src)
    out = Path(args.out) if args.out else cfg.run_dir / "analysis" / "paper" / "numbers.tex"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render([(k, v, s) for k, (v, s) in seen.items()]), newline="\n")
    missing = [k for k, (v, _) in seen.items() if "??" in v]
    print(f"{len(seen)} macros -> {out}; {len(missing)} not yet available")
    if missing:
        print("missing:", " ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
