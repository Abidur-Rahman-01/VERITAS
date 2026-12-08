"""Short-horizon extension (spec 6.4): does the next-action effect reach the tests?

For a stratified subset of item units, the agent continues for k steps from the checkpoint
under NONE, REAL and TWIN (packet delivered as at the checkpoint, no further evidence), and the
final patch is graded with the v4 grader. Outcome: change in the FAIL_TO_PASS pass fraction from
the checkpoint's own patch. Seeds are shared across conditions (common random numbers).
"""

from __future__ import annotations

import threading
from collections import defaultdict
from typing import Callable

import numpy as np

from ..agent import Agent, AgentState
from ..backend import Backend
from ..grading import PASSING, Grade, grade
from ..sandbox import open_sandbox
from ..tasks import Task
from ..util import atomic_write_json, read_json, stable_unit_interval
from .conditions import condition_messages
from .config import TcavConfig
from .estimands import aggregate
from .pipeline import run_jobs, select_units
from .sandbox import open_checkpoint
from .store import Source, Store


def f2p_fraction(result: Grade) -> float | None:
    if result.status not in ("resolved", "unresolved") or not result.fail_to_pass:
        return None
    return float(np.mean([v in PASSING for v in result.fail_to_pass.values()]))


def _grade(source: Source, task: Task, patch: str) -> Grade:
    cfg = source.study_cfg.sandbox
    return grade(task, patch, cfg, opener=lambda: open_sandbox(cfg, task.image,
                                                                local_source=task.image,
                                                                setup=task.setup))


def kstep_units(cfg: TcavConfig, store: Store, selection: dict) -> list[tuple[str, str]]:
    """Up to n_per_stratum (family, stratum) item units with a verified twin."""
    groups: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for key in selection["checkpoints"]:
        path = store.dir / "units" / f"{key}.json"
        if not path.exists():
            continue
        for item in read_json(path)["items"]:
            if item["twin"] is not None and item.get("sampled", True):
                groups[(item["family"], item["stratum"])].append((key, item["evidence_id"]))
    chosen: list[tuple[str, str]] = []
    for members in groups.values():
        members.sort(key=lambda u: stable_unit_interval("tcav-kstep", *u))
        chosen += members[:cfg.kstep.n_per_stratum]
    return sorted(chosen)


def run_kstep(cfg: TcavConfig, source: Source, store: Store, backend: Backend,
              count_tokens: Callable[[str], int], workers: int = 1) -> dict:
    selection = select_units(cfg, source, store)
    tasks = source.tasks()
    token_cap = source.study_cfg.evidence.packet_token_cap
    lock = threading.Lock()
    baselines: dict[str, float | None] = {}

    def baseline(key: str, export: dict) -> float | None:
        path = store.path("kstep", key, "baseline.json")
        with lock:
            if key in baselines:
                return baselines[key]
            if path.exists():
                baselines[key] = read_json(path)["f2p_fraction"]
                return baselines[key]
        result = _grade(source, tasks[export["task_id"]], export["diff"])
        value = f2p_fraction(result)
        with lock:
            atomic_write_json(path, {"f2p_fraction": value, "grade": result.to_json()})
            baselines[key] = value
        return value

    jobs = [(key, eid, cond, j) for key, eid in kstep_units(cfg, store, selection)
            for cond in cfg.kstep.conditions for j in range(cfg.kstep.n_samples)]

    def work(job) -> bool:
        key, evidence_id, condition, j = job
        out = store.path("kstep", key, evidence_id, f"{condition}_{j}.json")
        if out.exists():
            return False
        export = source.export(key)
        task = tasks[export["task_id"]]
        unit = read_json(store.dir / "units" / f"{key}.json")
        item = next(i for i in unit["items"] if i["evidence_id"] == evidence_id)
        items = {"NONE": [], "REAL": [item["real"]], "TWIN": [item["twin"]]}[condition]
        messages, included = condition_messages(export, items, token_cap, count_tokens)
        before = baseline(key, export)
        seed = cfg.kstep.seed_base + j
        sandbox, _ = open_checkpoint(source.study_cfg, task, export)
        try:
            state = AgentState.from_json(export["agent_state"])
            state.messages = messages
            start_step = state.step
            agent_cfg = source.study_cfg.agent.model_copy(
                update={"max_steps": start_step + cfg.kstep.k})
            result = Agent(backend, sandbox, agent_cfg, source.study_cfg.cost, None, seed).run(state)
        finally:
            sandbox.close()
        graded = _grade(source, task, result.final_diff)
        after = f2p_fraction(graded)
        atomic_write_json(out, {
            "checkpoint_key": key, "evidence_id": evidence_id, "condition": condition, "j": j,
            "seed": seed, "included": included, "termination": result.termination,
            "steps": result.state.step - start_step, "edited": result.final_diff != export["diff"],
            "f2p_before": before, "f2p_after": after, "resolved": graded.status == "resolved",
            "grade_status": graded.status,
            "delta_f2p": None if before is None or after is None else after - before,
        })
        return True

    return run_jobs(store, "kstep", jobs, work, workers)


def kstep_report(cfg: TcavConfig, store: Store) -> dict:
    """Per unit: mean delta_f2p and resolve rate per condition; information = REAL - TWIN."""
    folder = store.dir / "kstep"
    if not folder.exists():
        return {"n_units": 0}
    rows = []
    for unit_dir in sorted(p for p in folder.glob("*/*") if p.is_dir()):
        key, evidence_id = unit_dir.parent.name, unit_dir.name
        by_condition: dict[str, list[dict]] = defaultdict(list)
        for path in unit_dir.glob("*.json"):
            record = read_json(path)
            by_condition[record["condition"]].append(record)

        def mean(cond: str, field: str, by_condition=by_condition) -> float | None:
            values = [r[field] for r in by_condition.get(cond, []) if r[field] is not None]
            return float(np.mean(values)) if values else None

        row = {"checkpoint_key": key, "evidence_id": evidence_id,
               "task_id": key.rsplit("__", 2)[0]}
        for cond in ("NONE", "REAL", "TWIN"):
            row[f"{cond}_delta_f2p"] = mean(cond, "delta_f2p")
            row[f"{cond}_resolved"] = mean(cond, "resolved")
        for name, (a, b) in {"information": ("REAL", "TWIN"), "presence": ("TWIN", "NONE")}.items():
            x, y = row[f"{a}_delta_f2p"], row[f"{b}_delta_f2p"]
            row[f"{name}_delta_f2p"] = None if x is None or y is None else x - y
        rows.append(row)
    out = {"n_units": len(rows), "rows": rows}
    for name in ("information", "presence"):
        vals = [(r[f"{name}_delta_f2p"], r["task_id"]) for r in rows
                if r[f"{name}_delta_f2p"] is not None]
        out[f"{name}_delta_f2p"] = aggregate([v for v, _ in vals], [t for _, t in vals],
                                             cfg.analysis.n_boot, cfg.analysis.seed)
    return out
