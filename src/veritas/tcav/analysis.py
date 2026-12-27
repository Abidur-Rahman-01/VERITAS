"""TCAV report: base rates, exclusions, per-stratum effects, ladder (T1), the preregistered
verdicts (T2-T4) with the Mantel-Haenszel robustness check, reliability, and, where they were
run, k-step, criterion (T5), selector and T7 sections.

This is the only place where sampled actions meet the outcome plane (gold files): each sampled
action is scored goal-directed or not here, never during sampling.
"""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from ..stats import safe_spearman
from ..tools import ToolCall
from ..util import atomic_write_json, atomic_write_text, read_json
from .actions import Action, action_from_call, edit_overlaps_gold, goal_directed
from .config import CONDITIONS, TcavConfig
from .criterion import branch_outcomes, criterion
from .estimands import (
    aggregate,
    excludes_zero,
    ladder_test,
    mantel_haenszel,
    rate,
    rho_difference,
    split_half,
    unit_effects,
    verdict,
)
from .evaluate import evaluate_report
from .kstep import kstep_report
from .pipeline import select_units
from .store import Source, Store


def _score(record: dict, unit: dict, rel: dict) -> dict:
    """Goal-directed flags (all, even j, odd j) and status counts for one condition file."""
    flags, even, odd = [], [], []
    statuses: Counter = Counter()
    kinds: Counter = Counter()
    overlaps = []
    for sample in record.get("samples", []):
        statuses[sample["status"]] += 1
        action: Action | None = None
        if sample["call"]:
            call = ToolCall(sample["call"]["name"], sample["call"]["arguments"])
            action = action_from_call(call, unit["roots"], unit["cwd"])
            kinds[action.kind] += 1
            overlap = edit_overlaps_gold(action, rel["hunks"])
            if overlap is not None:
                overlaps.append(overlap)
        flag = goal_directed(action, rel["files"])
        flags.append(flag)
        (even if sample["j"] % 2 == 0 else odd).append(flag)
    return {"p": rate(flags), "p_even": rate(even), "p_odd": rate(odd), "n": len(flags),
            "status": dict(statuses), "kinds": dict(kinds),
            "edit_overlap": rate(overlaps)}


def collect(cfg: TcavConfig, store: Store, selection: dict) -> dict:
    checkpoints, items, sets, exclusions = [], [], [], defaultdict(Counter)
    yield_counts: dict[str, Counter] = defaultdict(Counter)
    status_by_condition: dict[str, Counter] = defaultdict(Counter)
    coverage: Counter = Counter()
    for key in selection["checkpoints"]:
        rel_path, unit_path = store.dir / "relevance" / f"{key}.json", store.dir / "units" / f"{key}.json"
        if not rel_path.exists():
            exclusions["checkpoint"]["no_relevance"] += 1
            continue
        rel = read_json(rel_path)
        coverage[rel["coverage_status"].split(":")[0]] += 1
        if not unit_path.exists():
            exclusions["checkpoint"]["no_units"] += 1
            continue
        unit = read_json(unit_path)
        scored: dict[str, dict] = {}

        def load(rel_out: str, condition: str, unit=unit, rel=rel) -> dict | None:
            path = store.dir / "samples" / rel_out
            if not path.exists():
                return None
            record = read_json(path)
            if record.get("skipped"):
                exclusions[condition][record["skipped"]] += 1
                return None
            result = _score(record, unit, rel)
            status_by_condition[condition].update(result["status"])
            return result

        for condition in ("NONE", "L3", "L2", "L1"):
            result = load(f"{key}/{condition}.json", condition)
            if result:
                scored[condition] = result
        if unit["ladder_reason"]:
            exclusions["ladder"][unit["ladder_reason"]] += 1
        p_none = scored.get("NONE", {}).get("p")
        ceiling = p_none is not None and p_none > cfg.analysis.ceiling
        checkpoints.append({"checkpoint_key": key, "task_id": unit["task_id"],
                            "restore_mode": rel.get("restore_mode"), "ceiling": ceiling,
                            **{c: scored[c]["p"] for c in scored},
                            **{f"{c}_n": scored[c]["n"] for c in scored},
                            **{f"{c}_even": scored[c]["p_even"] for c in scored},
                            **{f"{c}_odd": scored[c]["p_odd"] for c in scored}})
        for item in unit["items"]:
            result = item["twin_result"]
            yield_counts[item["family"]]["ok" if result["ok"] else "excluded"] += 1
            if not result["ok"]:
                exclusions[f"twin_{item['family']}"][result["reason"].split(":")[0]] += 1
                continue
            if not item.get("sampled", True):
                continue  # twinned only for the ALL set
            row = {"checkpoint_key": key, "task_id": unit["task_id"], "arm": item.get("arm", ""),
                   "evidence_id": item["evidence_id"], "family": item["family"],
                   "stratum": item["stratum"], "aev_single": item["aev_single"],
                   "ceiling": ceiling, "NONE": p_none,
                   "NONE_even": scored.get("NONE", {}).get("p_even"),
                   "NONE_odd": scored.get("NONE", {}).get("p_odd"),
                   "NONE_n": scored.get("NONE", {}).get("n")}
            for condition in ("REAL", "TWIN", "PARA"):
                res = load(f"{key}/{item['evidence_id']}/{condition}.json", condition)
                row[condition] = res["p"] if res else None
                row[f"{condition}_even"] = res["p_even"] if res else None
                row[f"{condition}_odd"] = res["p_odd"] if res else None
                row[f"{condition}_n"] = res["n"] if res else None
            row.update(unit_effects(row))
            items.append(row)
        unit_set = unit.get("set")
        if unit_set is not None:
            row = {"checkpoint_key": key, "task_id": unit["task_id"], "arm": "ALL",
                   "aev": unit_set.get("aev_ll"), "NONE": p_none, "reason": unit_set["reason"]}
            for condition in ("REAL", "TWIN"):
                res = load(f"{key}/ALL/{condition}.json", f"ALL_{condition}")
                row[condition] = res["p"] if res else None
            row.update(unit_effects(row))
            sets.append(row)
    return {"checkpoints": checkpoints, "items": items, "sets": sets,
            "twin_yield": {f: {**dict(c), "yield": c["ok"] / max(1, sum(c.values()))}
                           for f, c in sorted(yield_counts.items())},
            "exclusions": {k: dict(v) for k, v in exclusions.items()},
            "status_by_condition": {k: dict(v) for k, v in status_by_condition.items()},
            "coverage": dict(coverage)}


def _half_effect(row: dict, half: str, a: str, b: str) -> float | None:
    x, y = row.get(f"{a}_{half}"), row.get(f"{b}_{half}")
    return None if x is None or y is None else x - y


def summarize(cfg: TcavConfig, data: dict) -> dict:
    n_boot, seed = cfg.analysis.n_boot, cfg.analysis.seed
    checkpoints = data["checkpoints"]
    usable = [c for c in checkpoints if not c["ceiling"]]
    base = [c["NONE"] for c in checkpoints if c.get("NONE") is not None]
    report: dict = {
        "n_checkpoints": len(checkpoints),
        "n_ceiling_excluded": sum(c["ceiling"] for c in checkpoints),
        "base_rate_NONE": aggregate(base, [c["task_id"] for c in checkpoints
                                           if c.get("NONE") is not None], n_boot, seed),
        "status_by_condition": data["status_by_condition"],
        "no_action_share": {
            c: (s.get("no_action", 0) + s.get("context_exceeded", 0)) / max(1, sum(s.values()))
            for c, s in data["status_by_condition"].items()},
        "exclusions": data["exclusions"], "coverage": data["coverage"],
        "twin_yield": data["twin_yield"],
        "restore_modes": dict(Counter(c["restore_mode"] for c in checkpoints)),
    }
    report["T1_ladder"] = ladder_test(usable, n_boot, seed)
    ladder_halves = [(a, b) for a, b in ((_half_effect(c, "even", "L3", "L1"),
                                          _half_effect(c, "odd", "L3", "L1")) for c in usable)
                     if a is not None and b is not None]
    report["ladder_split_half"] = split_half([a for a, _ in ladder_halves],
                                             [b for _, b in ladder_halves])
    items = [r for r in data["items"] if not r["ceiling"]]
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in items:
        groups[f"{row['family']}|{row['stratum']}"].append(row)
        groups[f"all|{row['stratum']}"].append(row)
        pool = POOLS.get(row["family"])
        if pool:
            groups[f"{pool}|{row['stratum']}"].append(row)
    effects = {}
    for name, rows in sorted(groups.items()):
        entry = {}
        for estimand in ("presence", "information", "para_gap"):
            vals = [(r[estimand], r["task_id"]) for r in rows if r[estimand] is not None]
            entry[estimand] = aggregate([v for v, _ in vals], [t for _, t in vals], n_boot, seed)
        both = [(r["presence"] - r["information"], r["task_id"]) for r in rows
                if r["presence"] is not None and r["information"] is not None]
        entry["presence_minus_information"] = aggregate([v for v, _ in both],
                                                        [t for _, t in both], n_boot, seed)
        effects[name] = entry
    report["effects"] = effects
    halves = [(a, b) for a, b in ((_half_effect(r, "even", "REAL", "TWIN"),
                                   _half_effect(r, "odd", "REAL", "TWIN")) for r in items)
              if a is not None and b is not None]
    report["information_split_half"] = split_half([a for a, _ in halves], [b for _, b in halves])
    with_aev = [r for r in items if r["aev_single"] is not None and r["presence"] is not None
                and r["information"] is not None]
    report["exploratory_T4_preview"] = {
        "label": "exploratory, Stage 0; T4 is tested in Stage 1",
        "n": len(with_aev),
        "rho_aev_presence": safe_spearman([r["aev_single"] for r in with_aev],
                                          [r["presence"] for r in with_aev]),
        "rho_aev_information": safe_spearman([r["aev_single"] for r in with_aev],
                                             [r["information"] for r in with_aev]),
    }
    report["hypotheses"] = hypotheses(cfg, items, with_aev, effects)
    mean_rates = {}
    for condition in CONDITIONS:
        rows = usable if condition in ("NONE", "L3", "L2", "L1") else items
        values = [r[condition] for r in rows if r.get(condition) is not None]
        mean_rates[condition] = float(np.mean(values)) if values else None
    report["mean_rates"] = mean_rates
    return report


# Pooled family groups named by the hypotheses (spec 5): T2 on observed families, T3 on opinions.
POOLS = {"F1": "observed", "F2": "observed", "F3": "observed", "F4": "observed",
         "F5": "opinion", "F6": "opinion"}


def hypotheses(cfg: TcavConfig, items: list[dict], with_aev: list[dict], effects: dict) -> dict:
    """The preregistered decisions computed from this run (spec 5). T1 is in T1_ladder; T5 and
    T7 in their own sections; T6 compares runs (python -m veritas.tcav.paper)."""
    n_boot, seed, delta = cfg.analysis.n_boot, cfg.analysis.seed, cfg.analysis.delta
    out: dict = {"delta": delta}
    observed = effects.get("observed|on_target", {})
    t2_rows = [r for r in items if POOLS.get(r["family"]) == "observed"
               and r["stratum"] == "on_target"]
    out["T2"] = {"group": "observed|on_target", "information": observed.get("information"),
                 "verdict": verdict(observed.get("information"), delta),
                 "robustness_MH_REAL_vs_TWIN": mantel_haenszel(t2_rows, "REAL", "TWIN",
                                                               n_boot, seed)}
    opinion = effects.get("opinion|on_target", {})
    t3_rows = [r for r in items if POOLS.get(r["family"]) == "opinion"
               and r["stratum"] == "on_target"]
    diff = opinion.get("presence_minus_information")
    out["T3"] = {"group": "opinion|on_target", "presence_minus_information": diff,
                 "supported": (None if excludes_zero(diff) is None
                               else bool(excludes_zero(diff) and diff["mean"] > 0)),
                 "robustness_MH_TWIN_vs_NONE": mantel_haenszel(t3_rows, "TWIN", "NONE",
                                                               n_boot, seed)}
    t4 = rho_difference([r["aev_single"] for r in with_aev], [r["presence"] for r in with_aev],
                        [r["information"] for r in with_aev],
                        [r["task_id"] for r in with_aev], n_boot, seed)
    lo = t4["ci95"][0]
    out["T4"] = {"rho_aev_presence_minus_rho_aev_information": t4,
                 "supported": None if lo is None else bool(lo > 0)}
    return out


def _fmt(agg: dict) -> str:
    if not agg or agg.get("n", 0) == 0 or agg.get("mean") is None:
        return "n = 0"
    lo, hi = agg["ci95"]
    ci = f"[{lo:+.3f}, {hi:+.3f}]" if lo is not None and hi is not None else "[n/a]"
    return f"{agg['mean']:+.3f} {ci} (n = {agg['n']}, tasks = {agg['n_tasks']})"


def markdown(report: dict) -> str:
    t1 = report["T1_ladder"]
    lines = [
        "# TCAV Stage 0 report", "",
        f"Checkpoints: {report['n_checkpoints']} (ceiling-excluded: "
        f"{report['n_ceiling_excluded']}); restore: {report['restore_modes']}; "
        f"coverage: {report['coverage']}", "",
        f"NONE base rate (goal-directed): {_fmt(report['base_rate_NONE'])}", "",
        "## T1 gold-hint ladder (Stage 0 gate)", "",
        f"- means: {t1.get('means')}", f"- monotone: {t1.get('monotone')}",
        f"- L3 - L1: {_fmt(t1.get('L3_minus_L1', {}))}",
        f"- L1 - NONE: {_fmt(t1.get('L1_minus_NONE', {}))}",
        f"- **supported: {t1.get('supported')}**",
        f"- split-half reliability of L3 - L1: {report['ladder_split_half']}", "",
        "## Presence and information by family and stratum", "",
        "| group | presence (TWIN-NONE) | information (REAL-TWIN) | presence - information "
        "| |REAL-PARA| |", "|---|---|---|---|---|",
    ]
    for name, e in report["effects"].items():
        lines.append(f"| {name} | {_fmt(e['presence'])} | {_fmt(e['information'])} | "
                     f"{_fmt(e['presence_minus_information'])} | {_fmt(e['para_gap'])} |")
    hyp = report.get("hypotheses", {})
    if hyp:
        t2, t3, t4 = hyp["T2"], hyp["T3"], hyp["T4"]
        lines += ["", f"## Preregistered decisions (delta = {hyp['delta']})", "",
                  f"- T2 information, {t2['group']}: {_fmt(t2['information'] or {})} -> "
                  f"**{t2['verdict']}**; Mantel-Haenszel OR REAL vs TWIN: "
                  f"{t2['robustness_MH_REAL_vs_TWIN']}",
                  f"- T3 presence - information, {t3['group']}: "
                  f"{_fmt(t3['presence_minus_information'] or {})} -> **{t3['supported']}**; "
                  f"MH OR TWIN vs NONE: {t3['robustness_MH_TWIN_vs_NONE']}",
                  f"- T4 rho(AEV_LL, presence) - rho(AEV_LL, information): "
                  f"{t4['rho_aev_presence_minus_rho_aev_information']} -> **{t4['supported']}**"]
    lines += ["", f"Information split-half reliability: {report['information_split_half']}", "",
              "## Twin yield by family (Stage 0 gate: >= 50% for F1 or F2)", ""]
    lines += [f"- {f}: {v}" for f, v in report["twin_yield"].items()]
    lines += ["", f"k-step extension: {report.get('kstep')}", ""]
    if "T5_criterion" in report:
        lines += ["## T5 criterion check (secondary)", "", f"{report['T5_criterion']}", ""]
    if "selector" in report:
        acc = report["selector"]["acceptance"]
        lines += ["## Selector (Stage 2)", "", f"- training units: {report['selector']['n_units']}",
                  f"- acceptance (real ranked above twin, held-out repos): {acc}", ""]
    if "T7_evaluate" in report:
        lines += ["## T7 end-to-end", "", f"- arms: {report['T7_evaluate']['arms']}",
                  f"- TCAV vs baselines: {report['T7_evaluate']['TCAV_vs']}", ""]
    lines += ["## Exclusions", ""]
    lines += [f"- {k}: {v}" for k, v in sorted(report["exclusions"].items())]
    lines += ["", "## Samples", "", f"- status by condition: {report['status_by_condition']}",
              f"- no-action share: {report['no_action_share']}", "",
              f"Exploratory T4 preview: {report['exploratory_T4_preview']}", ""]
    return "\n".join(lines)


def build_report(cfg: TcavConfig, source: Source, store: Store) -> dict:
    selection = select_units(cfg, source, store)
    data = collect(cfg, store, selection)
    report = summarize(cfg, data)
    kstep = kstep_report(cfg, store)
    if kstep["n_units"]:
        info = {(r["checkpoint_key"], r["evidence_id"]): r["information"] for r in data["items"]}
        pairs = [(info[(r["checkpoint_key"], r["evidence_id"])], r["information_delta_f2p"])
                 for r in kstep["rows"] if r["information_delta_f2p"] is not None
                 and info.get((r["checkpoint_key"], r["evidence_id"])) is not None]
        kstep["rho_next_action_vs_kstep_information"] = safe_spearman(
            [a for a, _ in pairs], [b for _, b in pairs])
        kstep["n_paired"] = len(pairs)
    report["kstep"] = {k: v for k, v in kstep.items() if k != "rows"}
    if selection.get("mode") == "validation":
        units = [{"checkpoint_key": r["checkpoint_key"], "task_id": r["task_id"],
                  "arm": r["arm"], "information": r["information"], "presence": r["presence"],
                  "aev": r["aev_single"]} for r in data["items"]]
        units += [{"checkpoint_key": r["checkpoint_key"], "task_id": r["task_id"], "arm": "ALL",
                   "information": r["information"], "presence": r["presence"], "aev": r["aev"]}
                  for r in data["sets"]]
        report["T5_criterion"] = criterion(cfg, units,
                                           branch_outcomes(source.validate_rows()))
    selector_report = store.dir / "selector" / "report.json"
    if selector_report.exists():
        report["selector"] = read_json(selector_report)
    evaluation = evaluate_report(cfg, store)
    if evaluation["n_runs"]:
        report["T7_evaluate"] = evaluation
    report["source_run_dir"] = selection["source_run_dir"]
    report["config_sha256"] = cfg.digest()
    atomic_write_json(store.path("report.json"), report)
    atomic_write_text(store.path("report.md"), markdown(report))
    return report
