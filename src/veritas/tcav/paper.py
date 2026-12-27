"""Paper numbers from frozen TCAV reports: one command, no hand-copied numbers (spec goal 6).

    python -m veritas.tcav.paper --config configs/tcav/stage0_a1_lite.yaml \\
        --config configs/tcav/stage1_a1_lite.yaml ... --out paper_tcav/generated

Reads ``runs/tcav/<tcav_id>/report.json`` of every config (never re-analyses), and writes
``macros.tex`` (one ``\\newcommand`` per number, prefixed by the run), ``t6_table.tex`` (T6: the
information effect on observed families per run, with Cochran's Q and I^2 across runs) and
``results.json`` (everything used, with each report's config digest). A missing report is an
error: every number in the paper must come from a finished run.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from ..util import atomic_write_json, atomic_write_text, read_json
from .config import load_tcav_config
from .estimands import heterogeneity

_DIGITS = "Zero One Two Three Four Five Six Seven Eight Nine".split()


def macro_prefix(tcav_id: str) -> str:
    """'a1-lite-stage0' -> 'AOneLiteStageZero' (LaTeX macro names are letters only)."""
    words = re.split(r"[^A-Za-z0-9]+", tcav_id)
    out = []
    for word in words:
        for part in re.findall(r"[A-Za-z]+|[0-9]", word):
            out.append(_DIGITS[int(part)] if part.isdigit() else part.capitalize())
    return "".join(out)


def _num(value, digits: int = 3, signed: bool = False) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    return f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"


def _agg(name: str, agg: dict | None, out: dict, signed: bool = True) -> None:
    agg = agg or {}
    lo, hi = agg.get("ci95", [None, None])
    out[name] = _num(agg.get("mean"), signed=signed)
    out[f"{name}Lo"] = _num(lo, signed=signed)
    out[f"{name}Hi"] = _num(hi, signed=signed)
    out[f"{name}N"] = _num(agg.get("n"))
    out[f"{name}Tasks"] = _num(agg.get("n_tasks"))


def run_numbers(report: dict) -> dict[str, str]:
    """The curated numbers of one report, keyed by macro suffix."""
    n: dict[str, str] = {}
    n["Checkpoints"] = _num(report.get("n_checkpoints"))
    n["CeilingExcluded"] = _num(report.get("n_ceiling_excluded"))
    _agg("BaseRate", report.get("base_rate_NONE"), n, signed=False)
    t1 = report.get("T1_ladder", {})
    for rung in ("L3", "L2", "L1"):
        n[f"Ladder{macro_prefix(rung)}"] = _num((t1.get("means") or {}).get(rung))
    _agg("LadderContrast", t1.get("L3_minus_L1"), n)
    n["TOneSupported"] = _num(t1.get("supported"))
    n["LadderReliability"] = _num((report.get("ladder_split_half") or {}).get("reliability"))
    n["InfoReliability"] = _num((report.get("information_split_half") or {}).get("reliability"))
    effects = report.get("effects", {})
    for group, label in (("observed|on_target", "Observed"), ("opinion|on_target", "Opinion"),
                         ("opinion|off_target", "OpinionOff"), ("all|on_target", "All")):
        e = effects.get(group, {})
        _agg(f"Info{label}", e.get("information"), n)
        _agg(f"Pres{label}", e.get("presence"), n)
        _agg(f"ParaGap{label}", e.get("para_gap"), n, signed=False)
    hyp = report.get("hypotheses", {})
    if hyp:
        n["Delta"] = _num(hyp.get("delta"), digits=2)
        n["TTwoVerdict"] = hyp["T2"].get("verdict") or "n/a"
        mh = hyp["T2"].get("robustness_MH_REAL_vs_TWIN", {})
        n["TTwoMHOR"], n["TTwoMHStable"] = _num(mh.get("odds_ratio"), 2), _num(mh.get("stable"))
        _agg("PresMinusInfoOpinion", hyp["T3"].get("presence_minus_information"), n)
        n["TThreeSupported"] = _num(hyp["T3"].get("supported"))
        mh = hyp["T3"].get("robustness_MH_TWIN_vs_NONE", {})
        n["TThreeMHOR"], n["TThreeMHStable"] = _num(mh.get("odds_ratio"), 2), _num(mh.get("stable"))
        t4 = hyp["T4"].get("rho_aev_presence_minus_rho_aev_information", {})
        lo, hi = t4.get("ci95", [None, None])
        n["TFourRhoPresence"], n["TFourRhoInformation"] = _num(t4.get("rho_1")), _num(t4.get("rho_2"))
        n["TFourDiff"], n["TFourLo"], n["TFourHi"] = (_num(t4.get("difference"), signed=True),
                                                      _num(lo, signed=True), _num(hi, signed=True))
        n["TFourN"] = _num(t4.get("n"))
        n["TFourSupported"] = _num(hyp["T4"].get("supported"))
    for family, y in sorted((report.get("twin_yield") or {}).items()):
        n[f"Yield{macro_prefix(family)}"] = _num(y.get("yield"), 2)
    for condition, share in sorted((report.get("no_action_share") or {}).items()):
        n[f"NoAction{macro_prefix(condition)}"] = _num(share, 3)
    kstep = report.get("kstep") or {}
    n["KStepUnits"] = _num(kstep.get("n_units"))
    n["KStepRho"] = _num(kstep.get("rho_next_action_vs_kstep_information"), signed=True)
    t5 = report.get("T5_criterion")
    if t5:
        n["TFiveUnits"] = _num(t5.get("n_units"))
        for target, label in (("resolved", "Resolved"), ("f2p", "FTwoP")):
            info = (t5.get(target) or {}).get("information") or {}
            lo, hi = info.get("ci95", [None, None])
            n[f"TFive{label}RhoTcav"] = _num(info.get("rho_tcav"), signed=True)
            n[f"TFive{label}RhoAev"] = _num(info.get("rho_aev"), signed=True)
            n[f"TFive{label}Diff"] = _num(info.get("difference"), signed=True)
            n[f"TFive{label}Lo"], n[f"TFive{label}Hi"] = _num(lo, signed=True), _num(hi, signed=True)
        n["TFiveSeedReliability"] = _num((t5.get("outcome_seed_reliability") or {}).get("reliability"))
    selector = report.get("selector")
    if selector:
        n["SelectorUnits"] = _num(selector.get("n_units"))
        n["SelectorAccepted"] = _num((selector.get("acceptance") or {}).get("passed"))
    t7 = report.get("T7_evaluate")
    if t7:
        for arm, a in sorted(t7.get("arms", {}).items()):
            name = macro_prefix(arm)
            n[f"TSeven{name}Resolve"] = _num(a.get("resolve_rate"))
            n[f"TSeven{name}Tokens"] = _num(a.get("mean_tokens"), 0)
            n[f"TSeven{name}N"] = _num(a.get("n"))
        for base, c in sorted(t7.get("TCAV_vs", {}).items()):
            name = macro_prefix(base)
            lo, hi = c.get("ci95", [None, None])
            n[f"TSevenVs{name}Diff"] = _num(c.get("difference"), signed=True)
            n[f"TSevenVs{name}Lo"], n[f"TSevenVs{name}Hi"] = (_num(lo, signed=True),
                                                              _num(hi, signed=True))
            n[f"TSevenVs{name}HolmP"] = _num(c.get("holm_p"), 4)
    return n


def _tex_escape(text: str) -> str:
    return text.replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")


def t6_table(rows: list[dict]) -> tuple[str, dict]:
    estimates = []
    lines = [r"\begin{tabular}{llrrl}", r"\toprule",
             r"Run & Benchmark & Information (REAL$-$TWIN) & $n$ & T2 verdict \\", r"\midrule"]
    for row in rows:
        info = row["information"] or {}
        lo, hi = info.get("ci95", [None, None])
        estimates.append((info.get("mean"), lo, hi))
        ci = f"[{_num(lo, signed=True)}, {_num(hi, signed=True)}]"
        lines.append(f"{_tex_escape(row['tcav_id'])} & {_tex_escape(row['benchmark'])} & "
                     f"{_num(info.get('mean'), signed=True)} {ci} & {_num(info.get('n'))} & "
                     f"{row['verdict'] or 'n/a'} \\\\")
    het = heterogeneity(estimates)
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines) + "\n", het


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m veritas.tcav.paper")
    parser.add_argument("--config", action="append", required=True,
                        help="a TCAV config whose report.json is used (repeat for every run)")
    parser.add_argument("--out", default="paper_tcav/generated")
    args = parser.parse_args(argv)
    out = Path(args.out)
    macros = ["% Generated by python -m veritas.tcav.paper. Do not edit by hand.", ""]
    used, t6_rows = [], []
    for path in args.config:
        cfg = load_tcav_config(path)
        report_path = cfg.run_dir / "report.json"
        if not report_path.exists():
            print(f"missing report: {report_path} (run the report phase for {path})",
                  file=sys.stderr)
            return 1
        report = read_json(report_path)
        prefix = "tcav" + macro_prefix(cfg.tcav_id)
        for suffix, value in run_numbers(report).items():
            macros.append(f"\\newcommand{{\\{prefix}{suffix}}}{{{_tex_escape(value)}}}")
        macros.append("")
        source = cfg.source.config
        benchmark = "SWE-rebench-V2" if "rebench" in source else "SWE-bench Lite"
        hyp = report.get("hypotheses", {})
        if hyp and "stage1" in cfg.tcav_id:
            t6_rows.append({"tcav_id": cfg.tcav_id, "benchmark": benchmark,
                            "information": hyp["T2"].get("information"),
                            "verdict": hyp["T2"].get("verdict")})
        used.append({"config": path, "tcav_id": cfg.tcav_id, "report": str(report_path),
                     "config_sha256": report.get("config_sha256"), "benchmark": benchmark})
    table, het = t6_table(t6_rows)
    means = [(r["information"] or {}).get("mean") for r in t6_rows]
    sign_holds = None if not means or None in means else all(m > 0 for m in means)
    macros += [f"\\newcommand{{\\tcavTSixRuns}}{{{het['k']}}}",
               f"\\newcommand{{\\tcavTSixQ}}{{{_num(het.get('Q'), 2)}}}",
               f"\\newcommand{{\\tcavTSixISquared}}{{{_num(het.get('I2'), 2)}}}",
               f"\\newcommand{{\\tcavTSixPooled}}{{{_num(het.get('pooled_fixed'), signed=True)}}}",
               f"\\newcommand{{\\tcavTSixSignHolds}}{{{_num(sign_holds)}}}",
               ""]
    atomic_write_text(out / "macros.tex", "\n".join(macros))
    atomic_write_text(out / "t6_table.tex", table)
    atomic_write_json(out / "results.json", {"runs": used, "T6": {"rows": t6_rows,
                                                                    "heterogeneity": het}})
    print(f"wrote {out / 'macros.tex'}, {out / 't6_table.tex'}, {out / 'results.json'} "
          f"({len(used)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
