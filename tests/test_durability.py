"""Power-loss safety: a torn last line is set aside (its unit simply re-runs) and feature arrays
are written atomically, so 'unit_done' in the ledger always has a complete output behind it."""

import numpy as np

from veritas.ledger import Ledger
from veritas.util import atomic_write_npz, read_jsonl, repair_torn_tail


def test_torn_last_line_is_moved_aside_and_chain_verifies(tmp_path):
    ledger = Ledger(tmp_path / "ledger.jsonl")
    ledger.append("unit_done", unit="label", key="a")
    ledger.append("unit_done", unit="label", key="b")
    with open(tmp_path / "ledger.jsonl", "a", encoding="utf-8") as f:
        f.write('{"kind": "unit_done", "key": "c", "pre')  # power cut mid-write
    moved = repair_torn_tail(tmp_path / "ledger.jsonl")
    assert moved and moved.exists() and '"key": "c"' in moved.read_text()
    reopened = Ledger(tmp_path / "ledger.jsonl")
    assert reopened.completed("label") == {"a", "b"}
    reopened.append("unit_done", unit="label", key="c")  # the unit re-runs and records cleanly
    reopened.verify()


def test_intact_file_is_untouched(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text('{"x": 1}\n{"x": 2}\n', encoding="utf-8")
    assert repair_torn_tail(path) is None
    assert [r["x"] for r in read_jsonl(path)] == [1, 2]


def test_atomic_npz_round_trip_and_no_temp_left(tmp_path):
    target = tmp_path / "features" / "k.npz"
    atomic_write_npz(target, ids=np.asarray(["e1"], dtype=str), item=np.ones((1, 3), np.float32))
    data = np.load(target)
    assert data["ids"].tolist() == ["e1"] and data["item"].shape == (1, 3)
    assert [p.name for p in target.parent.iterdir()] == ["k.npz"]


def test_git_errors_name_the_exit_code_and_timeout(monkeypatch, tmp_path):
    """A cold page cache on a hard disk can make the first `git add -A` in a restored container
    slow; git gets a long limit, and a kill by timeout is reported as such (it was silent)."""
    import pytest

    from veritas.sandbox import ExecResult, Sandbox, SandboxError

    seen = {}

    class Fake(Sandbox):
        def exec(self, command, timeout=None):
            seen["timeout"] = timeout
            return ExecResult(137, "", 900.0)

    Fake.__abstractmethods__ = frozenset()  # only exec matters here
    fake = Fake.__new__(Fake)
    with pytest.raises(SandboxError, match=r"exit 137.*timed out"):
        fake.tree_hash()
    assert seen["timeout"] >= 900
