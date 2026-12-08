"""TCAV fixtures (imported by the tests that use them; not a conftest.py, because the v4
tests import the root conftest by module name): a real v4 run directory (collected by the v4 pipeline on the tiny calculator
repositories, local sandbox, fake actor) whose repositories also hold irrelevant modules, so
twins and the ladder L1 card have somewhere to point."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

from veritas.backend import FakeBackend
from veritas.study import Study
from veritas.util import atomic_write_json

# The v4 fixtures (tests/conftest.py), loaded by path under another module name.
_spec = importlib.util.spec_from_file_location("v4_fixtures", Path(__file__).parents[1] / "conftest.py")
v4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v4)
actor_policy, git, make_repo, score_fn = v4.actor_policy, v4.git, v4.make_repo, v4.score_fn

UTIL = '''"""Unrelated helpers."""


def format_table(rows):
    return "\\n".join(str(r) for r in rows)


def parse_flag(text):
    return text.strip().lower() in ("1", "true", "yes")
'''
# An unrelated test file with one failing test (it never calls calc): the source of F1-F4 twins.
UTIL_TESTS = '''from util import format_table, parse_flag


def test_format_table_width():
    assert len(format_table([1])) == 3


def test_parse_flag_yes():
    assert parse_flag("yes")


def test_parse_flag_no():
    assert not parse_flag("no")
'''
HELPERS = '''class Registry:
    def register_item(self, name):
        return name

    def lookup(self, name):
        return None
'''


def make_tcav_repo(root, name: str) -> dict:
    row = make_repo(root, name)
    repo = root / name.replace("/", "__")
    (repo / "util.py").write_text(UTIL)
    (repo / "pkg").mkdir()
    (repo / "pkg" / "helpers.py").write_text(HELPERS)
    (repo / "tests" / "test_util.py").write_text(UTIL_TESTS)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "helpers")
    row["base_commit"] = git(repo, "rev-parse", "HEAD").strip()
    return row


def rewrite_fake(prompt: str) -> str:
    """Stands in for the actor's prose rewrite: every line of the note becomes a note about the
    twin location with the same step number or bullet and the same number of words."""
    locations = re.search(r"different location: (.*?)\. Rewrite", prompt, re.S).group(1)
    fill = f"inspect {locations.replace(',', '')}".split()
    lines = []
    for line in prompt.split("Note:\n", 1)[1].splitlines():
        prefix, body = re.match(r"(\s*(?:\d+\.|-)\s*)?(.*)", line).groups()
        n = len(body.split())
        lines.append((prefix or "") + " ".join((fill * n)[:n]))
    return "\n".join(lines)


def tcav_policy(messages: list[dict], seed: int) -> str:
    """The v4 fake actor, plus: a twin rewrite request is answered by ``rewrite_fake``, and at a
    checkpoint whose packet names calc.py the agent opens calc.py, otherwise it opens util.py.
    So REAL and L3/L2 are goal-directed, TWIN, L1 and NONE are not."""
    last = str(messages[-1].get("content") or "")
    if len(messages) == 1 and last.startswith("Below is a note"):
        return rewrite_fake(last)
    if last.startswith("[HARNESS"):
        path = "calc.py" if "calc.py" in last else "util.py"
        return ('<tool_call>{"name": "str_replace_editor", "arguments": '
                f'{{"command": "view", "path": "{path}"}}}}</tool_call>')
    return actor_policy(messages, seed)


@pytest.fixture
def tcav_backend() -> FakeBackend:
    return FakeBackend(tcav_policy, scorer=score_fn)


@pytest.fixture
def v4_run(tmp_path):
    """(path to the v4 config, StudyConfig) after prepare + collect, like a real v4 run dir."""
    rows = [make_tcav_repo(tmp_path / "repos", f"org/repo{i}") for i in range(3)]
    dataset = tmp_path / "dataset.jsonl"
    dataset.write_text("".join(json.dumps(r) + "\n" for r in rows))
    raw = {
        "study_id": "v4mini", "root": str(tmp_path / "runs"),
        "sandbox": {"kind": "local", "command_timeout_seconds": 60, "grade_timeout_seconds": 120},
        "agent": {"max_steps": 6},
        "evidence": {"test_timeout_seconds": 60},
        "data": {"dataset_path": str(dataset), "created_after": "2025-01-01"},
        "collect_seeds": [10],
    }
    config_path = tmp_path / "v4.yaml"
    config_path.write_text(yaml.safe_dump(raw))
    from veritas.config import load_config

    cfg = load_config(config_path)
    study = Study(cfg, backend=FakeBackend(actor_policy, scorer=score_fn))
    study.prepare()
    atomic_write_json(study.dir / "split.json", {"tasks": {t: "train" for t in study.tasks}})
    assert study.collect()["failed"] == 0
    assert study.checkpoint_keys()
    return config_path, cfg
