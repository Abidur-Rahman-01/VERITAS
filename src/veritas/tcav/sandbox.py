"""Open a workspace at a v4 checkpoint, with a verified rebuild fallback."""

from __future__ import annotations

from ..config import StudyConfig
from ..sandbox import Sandbox, open_sandbox, restore_sandbox
from ..tasks import Task


def open_checkpoint(study_cfg: StudyConfig, task: Task, export: dict) -> tuple[Sandbox, str]:
    """Restore the checkpoint snapshot; if it is gone, rebuild the tree from the task's base
    image plus the exported diff. Either way the tree hash must equal the export's, else the
    workspace is closed and ``RuntimeError`` raised. Returns (sandbox, "snapshot" | "rebuild")."""
    mode = "snapshot"
    try:
        sandbox = restore_sandbox(study_cfg.sandbox, task.image, export["snapshot_id"])
    except Exception:  # noqa: BLE001 - any restore failure falls back to the verified rebuild
        sandbox = None
    if sandbox is None:
        mode = "rebuild"
        sandbox = open_sandbox(study_cfg.sandbox, task.image, local_source=task.image,
                               setup=task.setup)
        applied = sandbox.apply_patch(export["diff"], "tcav_rebuild")
        if applied.exit_code != 0:
            sandbox.close()
            raise RuntimeError(f"rebuild: checkpoint diff does not apply: {applied.output[-300:]}")
    if sandbox.tree_hash() != export["tree_hash"]:
        sandbox.close()
        raise RuntimeError(f"{mode}: tree hash differs from the export")
    return sandbox, mode
