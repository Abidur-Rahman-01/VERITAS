"""Growing a study after images arrive: retry gold for infrastructure errors, then extend the
split without moving any repository that is already assigned, then collect only the new tasks."""

from veritas.config import StudyConfig
from veritas.grading import Grade
from veritas.ledger import Ledger
from veritas.study import Study
from veritas.util import read_json


def make_study(tmp_path, dataset, fake_backend):
    cfg = StudyConfig.model_validate({
        "study_id": "grow",
        "root": str(tmp_path / "runs"),
        "sandbox": {"kind": "local", "command_timeout_seconds": 60, "grade_timeout_seconds": 120},
        "agent": {"max_steps": 10, "max_checkpoints": 1},
        "evidence": {"test_timeout_seconds": 60, "families": ["F1", "F6"]},
        "data": {"dataset_path": str(dataset), "created_after": "2025-01-01"},
        "split": {"train": 0.9, "dev": 0.1, "confirm": 0.0},
        "screen": {"seeds": [], "min_successes": 0, "max_successes": 0},
        "collect_seeds": [10],
    })
    return Study(cfg, backend=fake_backend)


def test_retry_regrades_only_infrastructure_errors_and_extend_keeps_assignments(
        tmp_path, dataset, fake_backend, monkeypatch):
    study = make_study(tmp_path, dataset, fake_backend)
    study.prepare()
    tasks = sorted(study.tasks)
    assert len(tasks) >= 2
    blocked = tasks[0]  # its "image" is missing on the first pass
    real_grade = study.grade
    missing = {blocked}

    def grade(task, patch):
        if task.instance_id in missing:
            return Grade(status="infrastructure_error", reason="No such image")
        return real_grade(task, patch)

    monkeypatch.setattr(study, "grade", grade)
    study.validate_gold()
    assert blocked not in study.gold_valid()
    study.make_split()
    first = read_json(study.dir / "split.json")
    assert blocked not in first["tasks"]
    assert study.collect()["failed"] == 0

    # Still missing: the retry records the attempt but leaves the unit open for a later retry.
    out = study.validate_gold(retry_infrastructure=True)
    assert out["total"] == 1 and out["failed"] == 1
    # The image arrives: the second retry grades it; already-valid tasks are never regraded.
    missing.clear()
    out = study.validate_gold(retry_infrastructure=True)
    assert out["total"] == 1 and out["ran"] == 1 and out["failed"] == 0
    assert blocked in study.gold_valid()

    study.make_split(extend=True)
    grown = read_json(study.dir / "split.json")
    for repo, part in first["repositories"].items():
        assert grown["repositories"][repo] == part  # nothing already assigned moves
    for task, part in first["tasks"].items():
        assert grown["tasks"][task] == part
    assert blocked in grown["tasks"]
    out = study.collect()
    assert out["ran"] == 1 and out["failed"] == 0  # only the new task is collected
    Ledger(study.dir / "ledger.jsonl").verify()


def test_gold_valid_uses_the_latest_grade(tmp_path, dataset, fake_backend):
    study = make_study(tmp_path, dataset, fake_backend)
    study.prepare()
    t = sorted(study.tasks)[0]
    study.append("gold.jsonl", {"task_id": t, "grade": {"status": "infrastructure_error"}})
    assert t not in study.gold_valid()
    study.append("gold.jsonl", {"task_id": t, "grade": {"status": "resolved"}})
    assert t in study.gold_valid()
