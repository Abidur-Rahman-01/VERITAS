import importlib.util
from pathlib import Path

import pytest

from veritas.config import SandboxConfig, StudyConfig
from veritas.sandbox import LocalSandbox
from veritas.tasks import task_from_row
from veritas.tcav.relevance import gold_functions, gold_hunks, python_functions
from veritas.tcav.sandbox import open_checkpoint

_spec = importlib.util.spec_from_file_location("v4_fixtures", Path(__file__).parents[1] / "conftest.py")
v4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v4)

PATCH = """diff --git a/m.py b/m.py
--- a/m.py
+++ b/m.py
@@ -1,4 +1,4 @@
 def a():
-    return 1
+    return 2


@@ -8,3 +8,4 @@ class K:
     def b(self):
         x = 1
+        y = 2
         return x
"""
SOURCE = """def a():
    return 1


class K:
    pass

    def b(self):
        x = 1
        return x
X = 3
"""


def test_gold_hunks_maps_changes_to_preimage_lines():
    assert gold_hunks(PATCH) == {"m.py": [(2, 2), (9, 9)]}


def test_gold_functions_innermost_in_change_order():
    assert gold_functions(SOURCE, [(2, 2), (9, 9)]) == ["a", "K.b"]
    assert [f[0] for f in python_functions(SOURCE)] == ["a", "K.b"]


def test_module_level_change_has_no_gold_function():
    assert gold_functions(SOURCE, [(11, 11)]) == []


def test_unparsable_source_gives_no_functions():
    assert python_functions("def (:") == []


def _task_and_export(tmp_path, edit: str):
    row = v4.make_repo(tmp_path / "repos", "org/r")
    task = task_from_row(row, "swe_bench_lite")
    cfg = SandboxConfig(kind="local", command_timeout_seconds=60)
    box = LocalSandbox(cfg, row["docker_image"])
    box.write_file("calc.py", box.read_file("calc.py").replace("a - b", edit, 1))
    export = {"snapshot_id": "gone-snapshot-id", "diff": box.diff(), "tree_hash": box.tree_hash()}
    box.close()
    study = StudyConfig.model_validate({"study_id": "s", "sandbox": cfg.model_dump()})
    return study, task, export


def test_open_checkpoint_rebuilds_missing_snapshot_with_same_tree(tmp_path):
    study, task, export = _task_and_export(tmp_path, "a + b")
    sandbox, mode = open_checkpoint(study, task, export)
    try:
        assert mode == "rebuild"
        assert sandbox.tree_hash() == export["tree_hash"]
    finally:
        sandbox.close()


def test_open_checkpoint_refuses_a_different_tree(tmp_path):
    study, task, export = _task_and_export(tmp_path, "a + b")
    export["tree_hash"] = "0" * 40
    with pytest.raises(RuntimeError, match="tree hash differs"):
        open_checkpoint(study, task, export)
