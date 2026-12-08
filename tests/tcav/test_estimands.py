import pytest

from veritas.tcav.estimands import aggregate, ladder_test, split_half, unit_effects


def test_unit_effects_hand_computed():
    e = unit_effects({"NONE": 0.25, "TWIN": 0.5, "REAL": 0.875, "PARA": 0.75})
    assert e == {"presence": 0.25, "information": 0.375, "para_gap": 0.125}
    assert unit_effects({"NONE": 0.1, "REAL": 0.2})["information"] is None


def test_aggregate_handles_empty_and_clusters():
    assert aggregate([], [], 100, 0)["n"] == 0
    out = aggregate([1.0, 1.0, 0.0, 0.0], ["a", "a", "b", "b"], 500, 0)
    assert out["mean"] == 0.5 and out["n_tasks"] == 2
    assert out["ci95"][0] <= 0.5 <= out["ci95"][1]


def test_ladder_test_supported_only_when_monotone_and_positive():
    rows = [{"task_id": f"t{i}", "NONE": 0.0, "L3": 0.9, "L2": 0.6, "L1": 0.1} for i in range(6)]
    out = ladder_test(rows, 500, 0)
    assert out["supported"] and out["monotone"]
    assert out["L3_minus_L1"]["mean"] == pytest.approx(0.8)
    flipped = [r | {"L2": 0.95} for r in rows]
    assert ladder_test(flipped, 500, 0)["supported"] is False
    assert ladder_test([], 500, 0)["supported"] is None


def test_split_half_spearman_brown():
    out = split_half([0.0, 0.5, 1.0, 0.25], [0.0, 0.5, 1.0, 0.25])
    assert out["reliability"] == pytest.approx(1.0)
    assert split_half([0.1], [0.1])["reliability"] is None
