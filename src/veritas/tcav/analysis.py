"""Stage 0 report: base rates, exclusions, per-stratum effects, ladder (T1), reliability.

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
from .estimands import aggregate, ladder_test, rate, split_half, unit_effects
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
    checkpoints, items, exclusions = [], [], defaultdict(Counter)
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
                            **{f"{c}_even": scored[c]["p_even"] for c in scored},
                            **{f"{c}_odd": scored[c]["p_odd"] for c in scored}})
        for item in unit["items"]:
            result = item["twin_result"]
            if not result["ok"]:
                exclusions[f"twin_{item['family']}"][result["reason"].split(":")[0]] += 1
                continue
            row = {"checkpoint_key": key, "task_id": unit["task_id"],
                   "evidence_id": item["evidence_id"], "family": item["family"],
                   "stratum": item["stratum"], "aev_single": item["aev_single"],
                   "ceiling": ceiling, "NONE": p_none,
                   "NONE_even": scored.get("NONE", {}).get("p_even"),
                   "NONE_odd": scored.get("NONE", {}).get("p_odd")}
            for condition in ("REAL", "TWIN", "PARA"):
                res = load(f"{key}/{item['evidence_id']}/{condition}.json", condition)
                row[condition] = res["p"] if res else None
                row[f"{condition}_even"] = res["p_even"] if res else None
                row[f"{condition}_odd"] = res["p_odd"] if res else None
            row.update(unit_effects(row))
            items.append(row)
    return {"checkpoints": checkpoints, "items": items,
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
    mean_rates = {}
    for condition in CONDITIONS:
        rows = usable if condition in ("NONE", "L3", "L2", "L1") else items
        values = [r[condition] for r in rows if r.get(condition) is not None]
        mean_rates[condition] = float(np.mean(values)) if values else None
    report["mean_rates"] = mean_rates
    return report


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
    lines += ["", f"Information split-half reliability: {report['information_split_half']}", "",
              "## Exclusions", ""]
    lines += [f"- {k}: {v}" for k, v in sorted(report["exclusions"].items())]
    lines += ["", "## Samples", "", f"- status by condition: {report['status_by_condition']}",
              f"- no-action share: {report['no_action_share']}", "",
              f"Exploratory T4 preview: {report['exploratory_T4_preview']}", ""]
    return "\n".join(lines)


def build_report(cfg: TcavConfig, source: Source, store: Store) -> dict:
    selection = select_units(cfg, source, store)
    report = summarize(cfg, collect(cfg, store, selection))
    report["source_run_dir"] = selection["source_run_dir"]
    report["config_sha256"] = cfg.digest()
    atomic_write_json(store.path("report.json"), report)
    atomic_write_text(store.path("report.md"), markdown(report))
    return report
