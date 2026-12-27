"""Read-only checks before any GPU time is spent: is the v4 data where the config says, can every
selected checkpoint be restored (or rebuilt), and does the agent's server answer and fit."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from ..backend import Backend
from ..ledger import Ledger, LedgerCorrupt
from ..util import atomic_write_json
from .config import TcavConfig
from .pipeline import select_units
from .store import Source, Store, server_config


def docker_image_exists(image: str) -> bool:
    try:
        return subprocess.run(["docker", "image", "inspect", image], capture_output=True,
                              timeout=60, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def local_image_exists(image: str) -> bool:
    """Local sandboxes: a snapshot is a directory under the temp dir; an image is a directory."""
    return (Path(tempfile.gettempdir()) / "veritas-local-snapshots" / image).exists() or \
        Path(image).is_dir()


def preflight(cfg: TcavConfig, source: Source, store: Store, backend: Backend,
              count_tokens: Callable[[str], int],
              image_exists: Callable[[str], bool] | None = None) -> dict:
    if image_exists is None:
        image_exists = (docker_image_exists if source.study_cfg.sandbox.kind == "docker"
                        else local_image_exists)
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "", warn: bool = False) -> bool:
        checks.append({"name": name, "ok": ok or warn, "warning": warn and not ok,
                       "detail": detail})
        return ok

    def finish() -> dict:
        result = {"ok": all(c["ok"] for c in checks), "source_run_dir": str(source.run_dir),
                  "resolved_from": source.resolved_from, "checks": checks}
        atomic_write_json(store.path("preflight.json"), result)
        return result

    run_dir = source.run_dir
    if not check("run_dir", run_dir.is_dir(), f"{run_dir} (from {source.resolved_from})"):
        return finish()
    try:
        Ledger(run_dir / "ledger.jsonl").verify()
        check("ledger", (run_dir / "ledger.jsonl").exists(), "hash chain verified")
    except LedgerCorrupt as exc:
        check("ledger", False, str(exc))
    if not check("tasks", (run_dir / "tasks.jsonl").exists() and (run_dir / "split.json").exists(),
                 "tasks.jsonl and split.json"):
        return finish()
    if cfg.select.mode == "validation" and not check(
            "validation_branches",
            (run_dir / "validate_plan.json").exists() and (run_dir / "validate.jsonl").exists(),
            "validate_plan.json and validate.jsonl (v4 RQ2 branches)"):
        return finish()
    selection = select_units(cfg, source, store)
    n = len(selection["checkpoints"])
    wanted = cfg.select.n_checkpoints
    check("checkpoints", n >= (wanted if wanted is not None else 1),
          f"{n} of {wanted if wanted is not None else 'all'} checkpoints with {cfg.select.families} items "
          f"({selection['n_candidates']} candidates); {len(selection['items'])} items")
    if n == 0:
        return finish()
    exports = {k: source.export(k) for k in selection["checkpoints"]}
    labelled = sum((run_dir / "labels" / f"{k}.json").exists() for k in exports)
    check("labels", labelled == n, f"{labelled}/{n} labelled (AEV_LL, exploratory only)",
          warn=True)
    para = sum(source.paraphrase(i) is not None for k, e in exports.items() for i in e["items"]
               if i["evidence_id"] in {u["evidence_id"] for u in selection["items"]})
    check("paraphrases", para > 0, f"{para}/{len(selection['items'])} items have an accepted "
          "v4 paraphrase (PARA condition)"
          + ("; the rest are generated in the twins phase" if cfg.twins.generate_paraphrases
             else ""), warn=True)
    tasks = source.tasks()
    snap = rebuild = missing = 0
    for export in exports.values():
        if image_exists(export["snapshot_id"]):
            snap += 1
        elif image_exists(tasks[export["task_id"]].image):
            rebuild += 1
        else:
            missing += 1
    check("snapshots", missing == 0, f"{snap} snapshot, {rebuild} rebuild from base image "
          f"(tree hash verified at use), {missing} missing")
    try:
        info = backend.info()
        # info() can answer without the generation server; a one-token generation cannot.
        backend.generate([{"role": "user", "content": "Reply with OK."}], None, seed=0,
                         temperature=0.0, max_new_tokens=4)
        check("backend", True, f"generation ok; {str(info)[:300]}")
    except Exception as exc:  # noqa: BLE001 - any failure means the server is not usable
        check("backend", False, repr(exc)[:300])
        return finish()
    backend_cfg = cfg.backend or source.study_cfg.backend
    if backend_cfg.kind == "hf_server":
        limit = server_config(cfg, source).max_context_tokens
        longest = max(sum(count_tokens(str(m.get("content") or "")) for m in e["messages"])
                      for e in exports.values())
        need = longest + source.study_cfg.evidence.packet_token_cap + cfg.sampling.max_new_tokens
        check("context", need <= limit, f"longest transcript {longest} + packet cap + "
              f"{cfg.sampling.max_new_tokens} new = {need} vs max_context_tokens {limit}")
    else:
        check("context", True, f"not checked for backend kind {backend_cfg.kind}; over-long "
              "prompts are recorded as context_exceeded", warn=True)
    return finish()
