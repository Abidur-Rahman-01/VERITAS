"""H1c end to end: actor B re-scores actor A's checkpoints (``cross-label``); both reports find the
pairs. Actor B's scorer is the exact negation of A's, so every item's AEV flips sign and the
cross-actor Spearman must be exactly -1 (a known answer, not just "some number")."""

from veritas import offline
from veritas.analysis import analyze
from veritas.backend import FakeBackend
from veritas.config import StudyConfig
from veritas.study import Study


def config(tmp_path, dataset, study_id):
    return StudyConfig.model_validate({
        "study_id": study_id,
        "root": str(tmp_path / "runs"),
        "sandbox": {"kind": "local", "command_timeout_seconds": 60, "grade_timeout_seconds": 120},
        "agent": {"max_steps": 10, "max_checkpoints": 2},
        "evidence": {"test_timeout_seconds": 60, "families": ["F1", "F2", "F3", "F6"]},
        "data": {"dataset_path": str(dataset), "created_after": "2025-01-01"},
        "split": {"train": 0.9, "dev": 0.1, "confirm": 0.0},
        "screen": {"seeds": [], "min_successes": 0, "max_successes": 0},
        "collect_seeds": [10],
        "probe": {"models": ["logistic"], "feature_sets": ["item", "full"], "folds": 2,
                  "cv_groups": "task"},
    })


def test_cross_actor_pairs_are_found_in_both_reports(tmp_path, dataset, fake_backend):
    cfg_a = config(tmp_path, dataset, "actor-a")
    a = Study(cfg_a, backend=fake_backend)
    a.prepare()
    a.validate_gold()
    a.make_split()
    assert a.collect()["failed"] == 0
    assert a.label()["failed"] == 0

    negated = FakeBackend(fake_backend.policy, scorer=lambda req: -fake_backend.scorer(req))
    b = Study(config(tmp_path, dataset, "actor-b"), backend=negated)
    out = b.cross_label(str(a.dir))
    assert out["failed"] == 0 and out["ran"] > 0

    h1c = analyze(a.dir, cfg_a, [b.dir])["RQ1_cross_actor_H1c"][str(b.dir)]
    assert h1c["n_pairs"] > 0, h1c
    assert h1c["spearman"] is not None and abs(h1c["spearman"] + 1.0) < 1e-9, h1c

    cross = offline.report(a, [b.dir], n_boot=50)["cross_actor"]["actor-b"]
    assert cross["n_items"] == h1c["n_pairs"]
    assert abs(cross["spearman_rho"] + 1.0) < 1e-9
    assert cross["sign_agreement"] == 0.0

    # The paper bundle is built only from the run's artefacts; verdicts come from CIs.
    from veritas import paper

    out = paper.build(a.dir, cfg_a)
    ids = [v["id"] for v in out["verdicts"]]
    assert "H1a" in ids and "H1b" in ids and any(i.startswith("H1c") for i in ids)
    h1c = next(v for v in out["verdicts"] if v["id"].startswith("H1c"))
    assert h1c["verdict"] == "SUPPORTED"  # rho = -1 < 0.6 with a degenerate CI at -1
    for name in ("tables.md", "tables.tex", "verdicts.md"):
        assert (a.dir / "analysis" / "paper" / name).exists()
    # figures need the optional `paper` extra (matplotlib); everything above does not
    import pytest

    pytest.importorskip("matplotlib")
    assert "fig2_auroc" in out["figures"] and "fig5_h1c" in out["figures"]
