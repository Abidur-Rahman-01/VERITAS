"""3-day configuration end to end on the scripted actor: no screening, task-grouped CV, and the
offline evaluations (self-judge, memorization control, exact offline policy evaluation)."""

from veritas import offline
from veritas.config import StudyConfig
from veritas.ledger import Ledger
from veritas.study import Study, round_robin_by_repo


def test_round_robin_by_repo_interleaves():
    keys = ["a1", "a2", "a3", "b1", "c1", "c2"]
    out = round_robin_by_repo(keys, lambda k: k[0])
    assert sorted(out) == sorted(keys)
    assert [k[0] for k in out[:3]] == ["a", "b", "c"]


def test_three_day_pipeline_with_offline_report(tmp_path, dataset, fake_backend):
    cfg = StudyConfig.model_validate({
        "study_id": "lite3d",
        "root": str(tmp_path / "runs"),
        "sandbox": {"kind": "local", "command_timeout_seconds": 60, "grade_timeout_seconds": 120},
        "agent": {"max_steps": 10, "max_checkpoints": 2},
        "evidence": {"test_timeout_seconds": 60, "families": ["F1", "F2", "F3", "F4", "F5", "F6"]},
        "data": {"dataset_path": str(dataset), "created_after": "2025-01-01"},
        "split": {"train": 0.9, "dev": 0.1, "confirm": 0.0},
        "screen": {"seeds": [], "min_successes": 0, "max_successes": 0},
        "collect_seeds": [10],
        "probe": {"models": ["logistic"], "feature_sets": ["item", "full"], "folds": 2,
                  "cv_groups": "task"},
    })
    study = Study(cfg, backend=fake_backend)
    study.prepare()
    study.validate_gold()
    assert set(study.zpd_tasks()) == study.gold_valid()  # no screen: every gold-valid task
    counts = study.make_split()
    assert counts["confirm"] == 0 and counts["train"] + counts["dev"] == len(study.gold_valid())
    assert study.collect()["failed"] == 0
    assert study.label()["failed"] == 0, list(study.ledger.events("unit_error"))[-1:]

    assert offline.self_judge(study)["failed"] == 0, list(study.ledger.events("unit_error"))[-1:]
    assert study.rows("self_judge.jsonl")
    assert offline.memorization(study)["failed"] == 0, list(study.ledger.events("unit_error"))[-1:]
    mem = study.rows("memorization.jsonl")
    assert mem and all("lp_without_issue" in r for r in mem)

    assert offline.verifier(study)["failed"] == 0, list(study.ledger.events("unit_error"))[-1:]
    assert all("p_yes" in r for r in study.rows("verifier.jsonl"))

    report = offline.report(study, [], n_boot=50)
    assert "sherloc_verifier" in report["rq3"]
    # H1a on observed (tool-produced) evidence separately from model opinions.
    assert {"harm_rate_observed", "harm_rate_model_opinion"} <= set(report["rq1"])
    # H1b split: a proper non-empty subset is best, vs. delivering nothing is best.
    nm = report["rq1"]["non_monotonicity"]
    assert {"n_multi_family", "best_proper_subset", "best_empty", "best_all"} <= set(nm)
    assert nm["best_proper_subset"] + nm["best_empty"] + nm["best_all"] == nm["n_multi_family"]
    # Holm-adjusted bootstrap p-values for the RQ3 contrasts, and a repository-held-out check.
    for c in report["rq3_contrasts"].values():
        assert 0 <= c["p_boot"] <= 1 and c["p_holm"] >= c["p_boot"] - 1e-12
    assert "rq3_repository_cv" in report
    assert report["rq1"]["n_items"] > 0
    assert 0.0 <= report["rq1"]["harm_rate"] <= 1.0
    assert "length_only" in report["rq3"] and "random" in report["rq3"]
    # "random" is the null distribution over many draws, not one draw; every score gets a
    # permutation p-value against it.
    null = report["rq3"]["random"]
    assert null["n_draws"] >= 100 and null["null_ci95"][0] <= null["auroc"] <= null["null_ci95"][1]
    assert all(0 < r["p_null"] <= 1 for k, r in report["rq3"].items() if k != "random")
    policies = report["offline_policies"]
    assert {"NONE", "ALL", "ORACLE"} <= set(policies)
    # ORACLE is the best subset at every checkpoint, so no policy can beat it on average.
    best = policies["ORACLE"]["mean_value"]
    assert all(p["mean_value"] <= best + 1e-9 for k, p in policies.items()
               if not k.startswith("_"))
    assert abs(policies["NONE"]["mean_value"]) < 1e-9  # v(empty) - v(empty)
    assert (study.dir / "analysis" / "offline.json").exists()
    Ledger(study.dir / "ledger.jsonl").verify()
