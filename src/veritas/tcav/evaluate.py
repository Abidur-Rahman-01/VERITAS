"""T7 (spec section 8): full rollouts on held-out tasks with the TCAV selector against ALL,
NONE, RANDOM-same-size and the v4 AEV_LL gate, under the v4 harness, caps and grader.

Every arm runs the same task with the same seed (common random numbers up to the first
checkpoint), the same evidence producers and the same packet token cap; only the policy differs.
Comparison: paired resolve-rate differences on (task, seed) blocks, clustered by task, Holm
across the baselines; token and credit cost per arm.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Callable

import numpy as np

from ..agent import Agent, initial_state
from ..backend import Backend
from ..policies import AllPolicy, NonePolicy, Policy
from ..stats import holm, paired_contrast
from ..study import Study
from ..util import atomic_write_json, read_json
from .config import TcavConfig
from .kstep import _grade
from .pipeline import run_jobs
from .selector import RandomSameSizeAsTcav, TcavPolicy
from .store import Source, Store


def source_study(source: Source, backend: Backend, count_tokens: Callable[[str], int]) -> Study:
    """The v4 study as a library (harness, producers, gate artefacts), at the resolved run dir."""
    cfg = source.study_cfg
    if source.run_dir != cfg.run_dir:
        cfg = cfg.model_copy(update={"root": str(Path(source.run_dir).parent),
                                     "study_id": Path(source.run_dir).name})
    study = Study(cfg, backend=backend)
    study.count_tokens = count_tokens
    return study


def make_arm(arm: str, study: Study, tcav: TcavPolicy, task) -> Policy:
    if arm == "TCAV":
        return tcav
    if arm == "RANDOM_SAME_SIZE":
        return RandomSameSizeAsTcav(tcav)
    if arm == "ALL":
        return AllPolicy()
    if arm == "NONE":
        return NonePolicy()
    if arm == "GATE":  # the v4 AEV_LL gate, from the v4 run's frozen artefacts
        return study.make_policy("GATE", task)
    raise ValueError(arm)


def rollout(study: Study, source: Source, backend: Backend, task, policy: Policy, seed: int):
    """One full v4-harness rollout under ``policy``, graded by the v4 grader."""
    sandbox = study.open(task)
    try:
        harness = study._harness(task, sandbox, policy, seed)
        state = initial_state(task.problem_statement, sandbox.workdir, sandbox,
                              profile=source.study_cfg.agent.profile, repo=task.repo)
        result = Agent(backend, sandbox, source.study_cfg.agent, source.study_cfg.cost,
                       harness, seed).run(state)
    finally:
        sandbox.close()
    return result, _grade(source, task, result.final_diff)


def held_out_tasks(cfg: TcavConfig, source: Source) -> list[str]:
    split = source.split()
    tasks = sorted(t for t, part in split.items() if part in cfg.evaluate.splits)
    return tasks[:cfg.evaluate.max_tasks] if cfg.evaluate.max_tasks else tasks


def run_evaluate(cfg: TcavConfig, source: Source, store: Store, backend: Backend,
                 count_tokens: Callable[[str], int], workers: int = 1) -> dict:
    study = source_study(source, backend, count_tokens)
    tcav = TcavPolicy.load(store, source.study_cfg.agent.credit_cap, count_tokens)
    tasks = source.tasks()
    jobs = [(t, s, a) for t in held_out_tasks(cfg, source) for s in cfg.evaluate.seeds
            for a in cfg.evaluate.arms]

    def work(job) -> bool:
        task_id, seed, arm = job
        out = store.path("evaluate", task_id, f"{arm}_{seed}.json")
        if out.exists():
            return False
        task = tasks[task_id]
        result, graded = rollout(study, source, backend, task,
                                 make_arm(arm, study, tcav, task), seed)
        delivered = [e for e in result.state.events if e.get("type") == "checkpoint"]
        atomic_write_json(out, {
            "task_id": task_id, "repo": task.repo, "seed": seed, "arm": arm,
            "termination": result.termination, "credits": result.credits,
            "tokens": result.state.prompt_tokens + result.state.completion_tokens,
            "n_checkpoints": len(delivered),
            "n_items_delivered": sum(len(e.get("included") or []) for e in delivered),
            "status": graded.status, "resolved": graded.status == "resolved",
            "diff": result.final_diff,
        })
        return True

    return run_jobs(store, "evaluate", jobs, work, workers)


def evaluate_report(cfg: TcavConfig, store: Store) -> dict:
    folder = store.dir / "evaluate"
    if not folder.exists():
        return {"n_runs": 0}
    runs = [read_json(p) for p in sorted(folder.glob("*/*.json"))]
    known = [r for r in runs if r["status"] in ("resolved", "unresolved")]
    by_arm: dict[str, dict[tuple[str, int], dict]] = defaultdict(dict)
    for r in known:
        by_arm[r["arm"]][(r["task_id"], r["seed"])] = r
    arms = {arm: {"n": len(rows), "resolve_rate": float(np.mean([r["resolved"] for r in
                                                                  rows.values()])),
                  "mean_tokens": float(np.mean([r["tokens"] for r in rows.values()])),
                  "mean_credits": float(np.mean([r["credits"] for r in rows.values()])),
                  "mean_items_delivered": float(np.mean([r["n_items_delivered"]
                                                         for r in rows.values()]))}
            for arm, rows in by_arm.items() if rows}
    contrasts, pvalues = {}, {}
    for baseline in [a for a in by_arm if a != "TCAV"]:
        blocks = sorted(set(by_arm.get("TCAV", {})) & set(by_arm[baseline]))
        if not blocks:
            continue
        a = [int(by_arm["TCAV"][b]["resolved"]) for b in blocks]
        b = [int(by_arm[baseline][b]["resolved"]) for b in blocks]
        contrasts[baseline] = paired_contrast(a, b, [blk[0] for blk in blocks],
                                              cfg.analysis.n_boot, cfg.analysis.seed)
        pvalues[baseline] = contrasts[baseline]["mcnemar_p"]
    adjusted = holm(pvalues) if pvalues else {}
    for baseline, p in adjusted.items():
        contrasts[baseline]["holm_p"] = p
    return {"n_runs": len(runs), "n_unknown_grade": len(runs) - len(known), "arms": arms,
            "TCAV_vs": contrasts}
