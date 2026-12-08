"""Format gate for a new agent (spec section 7): bare rollouts (no evidence) of the agent in the
v4 OpenHands harness on a fixed smoke sample. The agent passes when fewer than
``max_error_share`` of its turns are malformed (no parsable tool call) and at least
``min_resolved`` tasks resolve. The numbers are reported in the paper whatever the outcome."""

from __future__ import annotations

from typing import Callable

from ..agent import FORMAT_REMINDER
from ..backend import Backend
from ..openhands import NO_CALL_REPLY
from ..policies import NonePolicy
from ..util import atomic_write_json, read_json, stable_unit_interval
from .config import TcavConfig
from .evaluate import rollout, source_study
from .pipeline import run_jobs
from .store import Source, Store


def gate_tasks(cfg: TcavConfig, source: Source) -> list[str]:
    split = source.split()
    tasks = [t for t, part in split.items() if part in cfg.format_gate.splits]
    tasks.sort(key=lambda t: stable_unit_interval("format-gate", str(cfg.format_gate.seed), t))
    return tasks[:cfg.format_gate.n_tasks]


def turn_counts(messages: list[dict]) -> tuple[int, int]:
    """(assistant turns, malformed turns): a malformed turn is answered by the harness's
    no-call reply (OpenHands profile) or format reminder (legacy profile)."""
    turns = sum(m.get("role") == "assistant" for m in messages)
    errors = sum(m.get("role") == "user" and m.get("content") in (NO_CALL_REPLY, FORMAT_REMINDER)
                 for m in messages)
    return turns, errors


def run_format_gate(cfg: TcavConfig, source: Source, store: Store, backend: Backend,
                    count_tokens: Callable[[str], int], workers: int = 1) -> dict:
    study = source_study(source, backend, count_tokens)
    tasks = source.tasks()

    def work(task_id: str) -> bool:
        out = store.path("format_gate", f"{task_id}.json")
        if out.exists():
            return False
        result, graded = rollout(study, source, backend, tasks[task_id], NonePolicy(),
                                 cfg.format_gate.seed)
        turns, errors = turn_counts(result.state.messages)
        atomic_write_json(out, {"task_id": task_id, "seed": cfg.format_gate.seed,
                                "termination": result.termination, "turns": turns,
                                "malformed_turns": errors, "status": graded.status,
                                "resolved": graded.status == "resolved"})
        return True

    summary = run_jobs(store, "format_gate", gate_tasks(cfg, source), work, workers)
    report = format_gate_report(cfg, store)
    atomic_write_json(store.path("format_gate.json"), report)
    return {**summary, "passed": report["passed"], "report": str(store.dir / "format_gate.json")}


def format_gate_report(cfg: TcavConfig, store: Store) -> dict:
    rows = [read_json(p) for p in sorted((store.dir / "format_gate").glob("*.json"))]
    turns = sum(r["turns"] for r in rows)
    errors = sum(r["malformed_turns"] for r in rows)
    share = errors / turns if turns else None
    resolved = sum(r["resolved"] for r in rows)
    terminations: dict[str, int] = {}
    for r in rows:
        terminations[r["termination"]] = terminations.get(r["termination"], 0) + 1
    complete = len(rows) >= cfg.format_gate.n_tasks
    return {"n_tasks": len(rows), "complete": complete, "turns": turns,
            "malformed_turns": errors, "malformed_share": share, "resolved": resolved,
            "terminations": terminations, "max_error_share": cfg.format_gate.max_error_share,
            "min_resolved": cfg.format_gate.min_resolved,
            "passed": bool(complete and share is not None
                           and share < cfg.format_gate.max_error_share
                           and resolved >= cfg.format_gate.min_resolved)}
