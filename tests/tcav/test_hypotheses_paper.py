"""Preregistered decisions (T2-T4), the Mantel-Haenszel robustness check, T6 heterogeneity and
the paper macros, on synthetic values with known answers and on a real end-to-end report."""

import re

import tcav_fixtures
import yaml

from veritas.tcav.cli import main
from veritas.tcav.estimands import heterogeneity, mantel_haenszel, rho_difference, verdict
from veritas.tcav.paper import macro_prefix
from veritas.tcav.paper import main as paper_main
from veritas.util import read_json

tcav_backend = tcav_fixtures.tcav_backend
v4_run = tcav_fixtures.v4_run


def test_verdict_follows_the_preregistered_rule():
    assert verdict({"ci95": [0.01, 0.2]}, 0.05) == "supported"
    assert verdict({"ci95": [-0.03, 0.04]}, 0.05) == "equivalent"
    assert verdict({"ci95": [-0.03, 0.09]}, 0.05) == "inconclusive"
    assert verdict({"ci95": [-0.2, -0.1]}, 0.05) == "inconclusive"
    assert verdict({"ci95": [None, None]}, 0.05) is None


def test_rho_difference_is_positive_when_x_tracks_the_first_outcome():
    x = list(range(20))
    y1 = [v * 2 for v in x]                       # rho = 1
    y2 = [(-1) ** v for v in x]                    # rho near 0
    out = rho_difference(x, y1, y2, [f"t{i // 2}" for i in x], 300, 0)
    assert out["rho_1"] == 1.0 and out["difference"] > 0.8
    assert out["ci95"][0] is not None and out["ci95"][0] > 0


def test_mantel_haenszel_recovers_a_common_odds_ratio():
    # every stratum: a 12/16 vs 4/16 -> OR = (12*12)/(4*4) = 9
    rows = [{"task_id": f"t{i}", "REAL": 12 / 16, "REAL_n": 16, "TWIN": 4 / 16, "TWIN_n": 16}
            for i in range(8)]
    out = mantel_haenszel(rows, "REAL", "TWIN", 300, 0)
    assert abs(out["odds_ratio"] - 9.0) < 1e-9
    assert out["stable"] is True and out["n"] == 8
    # no difference -> OR 1, not stable
    flat = [{"task_id": f"t{i}", "REAL": 0.5, "REAL_n": 16, "TWIN": 0.5, "TWIN_n": 16}
            for i in range(8)]
    out = mantel_haenszel(flat, "REAL", "TWIN", 300, 0)
    assert abs(out["odds_ratio"] - 1.0) < 1e-9 and out["stable"] is False


def test_heterogeneity_is_zero_for_identical_runs_and_large_for_opposite_ones():
    same = heterogeneity([(0.1, 0.0, 0.2), (0.1, 0.0, 0.2)])
    assert same["Q"] == 0.0 and same["I2"] == 0.0 and abs(same["pooled_fixed"] - 0.1) < 1e-12
    apart = heterogeneity([(0.3, 0.25, 0.35), (-0.3, -0.35, -0.25)])
    assert apart["I2"] > 0.9


def test_macro_prefix_is_letters_only():
    assert macro_prefix("a1-lite-stage0") == "AOneLiteStageZero"
    assert macro_prefix("qwen3coder30b-lite-stage1") == "QwenThreeCoderThreeZeroBLiteStageOne"
    assert macro_prefix("RANDOM_SAME_SIZE") == "RandomSameSize"


def test_report_has_decisions_and_paper_writes_valid_macros(tmp_path, v4_run, tcav_backend):
    v4_config, _ = v4_run
    raw = {"tcav_id": "e2e-stage1", "root": str(tmp_path / "tcav"),
           "source": {"config": str(v4_config)},
           "select": {"splits": ["train"], "n_checkpoints": 3, "max_items": 6},
           "sampling": {"n_samples": 4}, "analysis": {"n_boot": 200, "delta": 0.05}}
    config = tmp_path / "tcav.yaml"
    config.write_text(yaml.safe_dump(raw))
    assert main(["all", "--config", str(config)], backend=tcav_backend) == 0
    report = read_json(tmp_path / "tcav" / "e2e-stage1" / "report.json")
    hyp = report["hypotheses"]
    assert hyp["delta"] == 0.05 and set(hyp) >= {"T2", "T3", "T4"}
    assert "robustness_MH_REAL_vs_TWIN" in hyp["T2"]
    assert "Preregistered decisions" in (tmp_path / "tcav" / "e2e-stage1" / "report.md").read_text()

    out = tmp_path / "generated"
    assert paper_main(["--config", str(config), "--out", str(out)]) == 0
    text = (out / "macros.tex").read_text()
    names = re.findall(r"\\newcommand\{\\([^}]*)\}", text)
    assert names and all(re.fullmatch(r"[A-Za-z]+", n) for n in names), names
    assert len(names) == len(set(names))
    assert r"\newcommand{\tcavETwoEStageOneTOneSupported}{yes}" in text
    assert r"\newcommand{\tcavTSixSignHolds}{n/a}" in text  # no F1-F4 items in this fixture
    assert (out / "t6_table.tex").read_text().startswith(r"\begin{tabular}")
    assert read_json(out / "results.json")["runs"][0]["tcav_id"] == "e2e-stage1"


def test_paper_refuses_a_missing_report(tmp_path):
    raw = {"tcav_id": "absent", "root": str(tmp_path / "tcav"), "source": {"config": "x.yaml"}}
    config = tmp_path / "tcav.yaml"
    config.write_text(yaml.safe_dump(raw))
    assert paper_main(["--config", str(config), "--out", str(tmp_path / "g")]) == 1


def test_preflight_takes_all_checkpoints_when_n_checkpoints_is_null(tmp_path, v4_run,
                                                                     tcav_backend):
    """Stage 1 configs select every checkpoint (n_checkpoints: null); a fixed minimum that the
    v4 run cannot meet must still fail."""
    v4_config, _ = v4_run
    for n, expected in ((None, 0), (1000, 1)):
        raw = {"tcav_id": f"pf-{n}", "root": str(tmp_path / "tcav"),
               "source": {"config": str(v4_config)},
               "select": {"splits": ["train"], "n_checkpoints": n, "max_items": None}}
        config = tmp_path / f"pf-{n}.yaml"
        config.write_text(yaml.safe_dump(raw))
        assert main(["preflight", "--config", str(config)], backend=tcav_backend) == expected
