"""TCAV phases: select -> relevance -> twins -> sample (-> analysis.report).

Every phase is resumable: a unit whose output file exists is skipped. Unit failures are logged
to the ledger and counted; a missing backend stops the phase (rerun to resume).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from ..backend import Backend
from ..evidence import EvidenceItem
from ..policies import canonical_order
from ..producers import ProducerContext, Producers
from ..util import atomic_write_json, read_json, sha256_json, sha256_text, stable_unit_interval
from .actions import normalize_path
from .conditions import condition_messages
from .config import LADDER_CONDITIONS, TcavConfig
from .ladder import ladder_cards
from .observed import OBSERVED, build_observed_twin, find_irrelevant_failures
from .paraphrase import own_paraphrase
from .relevance import compute_relevance, python_functions
from .sample import sample_next_action, sample_seed
from .sandbox import open_checkpoint
from .store import Source, Store
from .twins import TwinResult, build_twin

MODEL_OPINION = ("F5", "F6", "F7")


def select_units(cfg: TcavConfig, source: Source, store: Store) -> dict:
    """Checkpoints with at least one item of the selected families, in a fixed pseudo-random
    order; frozen in selection.json on first use."""
    path = store.dir / "selection.json"
    if path.exists():
        return read_json(path)
    if cfg.select.mode == "validation":
        return _select_validation(cfg, source, path)
    families = set(cfg.select.families)
    candidates = []
    for key in source.checkpoint_keys(cfg.select.splits):
        items = [i for i in source.export(key)["items"] if i["family"] in families]
        if items:
            candidates.append((key, sorted(items, key=lambda i: i["evidence_id"])))
    candidates.sort(key=lambda c: stable_unit_interval("tcav-select", str(cfg.select.seed), c[0]))
    chosen = candidates[:cfg.select.n_checkpoints]
    items = [{"key": key, "evidence_id": i["evidence_id"], "family": i["family"]}
             for key, its in chosen for i in its][:cfg.select.max_items]
    selection = {"source_run_dir": str(source.run_dir), "resolved_from": source.resolved_from,
                 "n_candidates": len(candidates), "checkpoints": [k for k, _ in chosen],
                 "items": items}
    atomic_write_json(path, selection)
    return selection


def _select_validation(cfg: TcavConfig, source: Source, path) -> dict:
    """The v4 RQ2 validation checkpoints: TOP and BOTTOM items (by AEV_LL) plus the ALL set."""
    plan = source.validation_plan()
    items = [{"key": c["key"], "evidence_id": c[arm.lower()]["evidence_id"],
              "family": c[arm.lower()]["family"], "arm": arm}
             for c in plan for arm in ("TOP", "BOTTOM")]
    selection = {"source_run_dir": str(source.run_dir), "resolved_from": source.resolved_from,
                 "mode": "validation", "n_candidates": len(plan),
                 "checkpoints": [c["key"] for c in plan], "items": items}
    atomic_write_json(path, selection)
    return selection


def _for_each(store: Store, phase: str, keys: list[str], work: Callable[[str], dict | None],
              workers: int = 1) -> dict:
    done = failed = skipped = 0

    def run(key: str):
        try:
            return "skipped" if work(key) is None else "done"
        except Exception as exc:  # noqa: BLE001 - logged per unit, counted, phase continues
            store.ledger.append("unit_error", phase=phase, unit=key, error=repr(exc)[:500])
            return "failed"

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for status in pool.map(run, keys):
            done += status == "done"
            failed += status == "failed"
            skipped += status == "skipped"
    summary = {"phase": phase, "done": done, "skipped": skipped, "failed": failed}
    store.ledger.append("phase", **summary)
    return summary


def run_jobs(store: Store, phase: str, jobs: list, work: Callable, workers: int = 1) -> dict:
    """Run ``work(job) -> bool`` (True = done, False = already done) for long rollout jobs:
    an exception is logged as a unit error and counted, and the phase continues."""
    def run(job):
        try:
            return "done" if work(job) else "skipped"
        except Exception as exc:  # noqa: BLE001 - logged per unit; a rerun retries it
            store.ledger.append("unit_error", phase=phase, unit=str(job), error=repr(exc)[:500])
            return "failed"

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        statuses = list(pool.map(run, jobs))
    summary = {"phase": phase, **{k: statuses.count(k) for k in ("done", "skipped", "failed")}}
    store.ledger.append("phase", **summary)
    return summary


def run_relevance(cfg: TcavConfig, source: Source, store: Store, workers: int = 1) -> dict:
    selection = select_units(cfg, source, store)
    tasks = source.tasks()

    def work(key: str) -> dict | None:
        out = store.path("relevance", f"{key}.json")
        if out.exists():
            return None
        export = source.export(key)
        task = tasks[export["task_id"]]
        sandbox, mode = open_checkpoint(source.study_cfg, task, export)
        try:
            rel = compute_relevance(sandbox, task, cfg.relevance.coverage,
                                    cfg.relevance.coverage_timeout)
        finally:
            sandbox.close()
        rel.update({"checkpoint_key": key, "restore_mode": mode,
                    "export_sha256": sha256_json(export)})
        atomic_write_json(out, rel)
        return rel

    return _for_each(store, "relevance", selection["checkpoints"], work, workers)


def run_twins(cfg: TcavConfig, source: Source, store: Store, backend: Backend,
              count_tokens: Callable[[str], int], workers: int = 1) -> dict:
    selection = select_units(cfg, source, store)
    tasks = source.tasks()
    wanted: dict[str, list[str]] = {}
    for unit in selection["items"]:
        wanted.setdefault(unit["key"], []).append(unit["evidence_id"])

    validation = selection.get("mode") == "validation"

    def generate(prompt: str) -> str:
        seed = int(sha256_text(prompt)[:8], 16)
        return backend.generate([{"role": "user", "content": prompt}], None, seed=seed,
                                temperature=0.0,
                                max_new_tokens=cfg.twins.rewrite_max_new_tokens).text

    def work(key: str) -> dict | None:
        out = store.path("units", f"{key}.json")
        if out.exists():
            return None
        rel_path = store.dir / "relevance" / f"{key}.json"
        if not rel_path.exists():
            raise RuntimeError("relevance missing for this checkpoint; run the relevance phase")
        rel = read_json(rel_path)
        export = source.export(key)
        task = tasks[export["task_id"]]
        labels = source.labels(key) or {}
        aev = {r["evidence_id"]: r.get("aev_single") for r in labels.get("items", [])}
        sandbox, _ = open_checkpoint(source.study_cfg, task, export)
        cache: dict[str, list] = {}

        def functions_of(path: str) -> list[tuple[str, int, int]]:
            if path not in cache:
                text = sandbox.read_file(path) if path in rel["repo_files"] else None
                cache[path] = python_functions(text) if text else []
            return cache[path]

        try:
            workspace = export["agent_state"].get("workspace") or ""
            roots = [r for r in (sandbox.workdir, workspace) if r]
            ladder = ladder_cards(rel, functions_of, count_tokens, export,
                                  cfg.twins.length_tolerance)
            by_id = {i["evidence_id"]: i for i in export["items"]}
            sampled = set(wanted.get(key, []))
            # The ALL set (validation mode) needs a twin for every item of the checkpoint.
            ids = list(by_id) if validation else wanted.get(key, [])
            results = {}
            for evidence_id in ids:  # model opinions first: observed twins run tests
                real = by_id[evidence_id]
                if real["family"] in MODEL_OPINION:
                    results[evidence_id] = build_twin(real, rel, roots, functions_of, generate,
                                                      count_tokens, cfg.twins.length_tolerance)
            observed_ids = [e for e in ids if by_id[e]["family"] in OBSERVED]
            failures = None
            if observed_ids:
                producers = Producers(sandbox, backend, source.study_cfg.evidence,
                                      source.study_cfg.cost)
                failures = find_irrelevant_failures(
                    sandbox, producers, rel, key, cfg.observed.max_test_files,
                    cfg.observed.max_failures, cfg.observed.trace_timeout)
                ctx = ProducerContext(export["task_id"], task.problem_statement, key,
                                      export["tree_hash"], export.get("environment_hash", ""),
                                      export["diff"])
                for evidence_id in observed_ids:
                    results[evidence_id] = build_observed_twin(
                        by_id[evidence_id], rel, failures, producers, ctx, count_tokens,
                        cfg.twins.length_tolerance)
                sandbox.restore_tree(export["tree_hash"])
        finally:
            sandbox.close()
        def paraphrase_of(real: dict) -> dict | None:
            para = source.paraphrase(real)
            if para is None and cfg.twins.generate_paraphrases:
                para = own_paraphrase(store, backend, real)
            return para

        arms = {u["evidence_id"]: u.get("arm", "") for u in selection["items"] if u["key"] == key}
        items = []
        for evidence_id in ids:
            real, twin = by_id[evidence_id], results.get(evidence_id)
            if twin is None:  # a family with no twin rule
                twin = TwinResult(evidence_id, real["family"], "unknown", False,
                                  "no_twin_rule_for_family")
            items.append({"evidence_id": evidence_id, "family": real["family"],
                          "arm": arms.get(evidence_id, ""), "sampled": evidence_id in sampled,
                          "real": real, "twin": twin.twin if twin.ok else None,
                          "twin_result": twin.to_json(), "stratum": twin.stratum,
                          "para": paraphrase_of(real), "aev_single": aev.get(evidence_id)})
        set_unit = None
        if validation:
            order = [i.evidence_id for i in canonical_order(
                [EvidenceItem.model_validate(by_id[e]) for e in by_id])]
            twins = {i["evidence_id"]: i["twin"] for i in items}
            missing = [i["twin_result"]["reason"] for i in items if i["twin"] is None]
            set_unit = {"real": [by_id[e] for e in order],
                        "twin": None if missing else [twins[e] for e in order],
                        "reason": missing[0] if missing else "",
                        "aev_ll": _full_set_aev(labels)}
        cwd = normalize_path(str(export["agent_state"].get("cwd") or ""), roots, "") or ""
        unit = {"checkpoint_key": key, "task_id": export["task_id"], "roots": roots, "cwd": cwd,
                "openhands": bool(workspace), "ladder": ladder if isinstance(ladder, dict) else None,
                "ladder_reason": ladder if isinstance(ladder, str) else "", "items": items,
                "set": set_unit,
                "observed_search": None if failures is None else {
                    "candidates": len(failures.candidates), "verified": failures.failing,
                    "reason": failures.reason}}
        atomic_write_json(out, unit)
        return unit

    return _for_each(store, "twins", selection["checkpoints"], work, workers)


def _full_set_aev(labels: dict) -> float | None:
    families = labels.get("families") or []
    for row in labels.get("rows", []):
        if row.get("kind") == "family_subset" and list(row.get("key") or []) == list(families):
            return row.get("aev_ll")
    return None


def sample_jobs(cfg: TcavConfig, unit: dict, only: set[str] | None) -> list[tuple[str, str, list[dict]]]:
    """(relative output path, condition, items) for every condition this unit can take."""
    wanted = set(cfg.sampling.conditions) & (only or set(cfg.sampling.conditions))
    key = unit["checkpoint_key"]
    jobs: list[tuple[str, str, list[dict]]] = []
    if "NONE" in wanted:
        jobs.append((f"{key}/NONE.json", "NONE", []))
    if unit.get("ladder"):
        for level in LADDER_CONDITIONS:
            if level in wanted:
                jobs.append((f"{key}/{level}.json", level, [unit["ladder"][level]]))
    for item in unit["items"]:
        if item["twin"] is None or not item.get("sampled", True):
            continue  # no verified twin: the unit is excluded, so not sampled
        for condition, payload in (("REAL", item["real"]), ("TWIN", item["twin"]),
                                   ("PARA", item["para"])):
            if condition in wanted and payload is not None:
                jobs.append((f"{key}/{item['evidence_id']}/{condition}.json", condition, [payload]))
    unit_set = unit.get("set")
    if unit_set and unit_set["twin"] is not None:  # TWIN-ALL: every item twinned at once
        for condition, payload in (("REAL", unit_set["real"]), ("TWIN", unit_set["twin"])):
            if condition in wanted:
                jobs.append((f"{key}/ALL/{condition}.json", condition, payload))
    return jobs


def run_sample(cfg: TcavConfig, source: Source, store: Store, backend: Backend,
               count_tokens: Callable[[str], int], workers: int = 1,
               only: set[str] | None = None) -> dict:
    selection = select_units(cfg, source, store)
    token_cap = source.study_cfg.evidence.packet_token_cap
    model = backend.info()
    jobs = []
    for key in selection["checkpoints"]:
        path = store.dir / "units" / f"{key}.json"
        if path.exists():
            unit = read_json(path)
            jobs += [(key, rel_out, condition, items)
                     for rel_out, condition, items in sample_jobs(cfg, unit, only)]
    exports: dict[str, dict] = {}

    def work(job_id: str) -> dict | None:
        key, rel_out, condition, items = jobs_by_id[job_id]
        out = store.path("samples", rel_out)
        if out.exists():
            return None
        export = exports.get(key) or exports.setdefault(key, source.export(key))
        messages, included = condition_messages(export, items, token_cap, count_tokens)
        record = {"checkpoint_key": key, "condition": condition, "included": included,
                  "packet_sha256": sha256_text(messages[-1]["content"]), "model": model}
        # A single item that does not fit the cap cannot be measured; a set (ALL) is rendered
        # like the v4 ALL arm: items over the cap are left out, and the record says which.
        if len(items) == 1 and not included:
            record["skipped"] = "over_packet_cap"
        else:
            openhands = bool(export["agent_state"].get("workspace"))
            record["samples"] = [
                {"j": j, "seed": sample_seed(cfg.sampling.seed_base, j, export["step"]),
                 **sample_next_action(backend, messages,
                                      seed=sample_seed(cfg.sampling.seed_base, j, export["step"]),
                                      openhands=openhands, max_turns=cfg.sampling.max_turns,
                                      max_new_tokens=cfg.sampling.max_new_tokens)}
                for j in range(cfg.sampling.n_samples)]
        atomic_write_json(out, record)
        return record

    jobs_by_id = {f"{key}/{rel_out}": (key, rel_out, c, items) for key, rel_out, c, items in jobs}
    # Backend errors are not unit failures: they stop the phase so a rerun resumes cleanly.
    summary = {"phase": "sample", "done": 0, "skipped": 0, "failed": 0}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for result in pool.map(work, list(jobs_by_id)):
            summary["done" if result is not None else "skipped"] += 1
    store.ledger.append("phase", **summary)
    return summary
