"""Stage 1 and 2 end to end on a real v4 run directory (local sandbox, fake actor):
observed-family twins, k-step extension, criterion check, selector, T7 rollouts."""

import json

import numpy as np
import tcav_fixtures
import yaml

from veritas.tcav.cli import main
from veritas.tcav.criterion import branch_outcomes, criterion
from veritas.tcav.selector import COLUMNS, choose_threshold, fit, predict
from veritas.util import read_json

tcav_backend = tcav_fixtures.tcav_backend
v4_run = tcav_fixtures.v4_run


def _config(tmp_path, v4_config, **extra):
    raw = {"tcav_id": "s1", "root": str(tmp_path / "tcav"),
           "source": {"config": str(v4_config)},
           "select": {"splits": ["train"], "n_checkpoints": 3, "max_items": 40,
                      "families": ["F1", "F2", "F3", "F4", "F5", "F6", "F7"]},
           "sampling": {"n_samples": 2}, "analysis": {"n_boot": 100},
           "kstep": {"n_per_stratum": 1, "k": 3, "n_samples": 1},
           "selector": {"min_units": 3, "folds": 3},
           "evaluate": {"splits": ["train"], "seeds": [30], "max_tasks": 1,
                        "arms": ["TCAV", "ALL", "NONE", "RANDOM_SAME_SIZE"]}, **extra}
    path = tmp_path / "s1.yaml"
    path.write_text(yaml.safe_dump(raw))
    return str(path)


def test_stage1_and_stage2_run_end_to_end(tmp_path, v4_run, tcav_backend):
    v4_config, _ = v4_run
    config = _config(tmp_path, v4_config)
    for phase in ("relevance", "twins", "sample", "kstep", "train-selector", "evaluate",
                  "report"):
        assert main([phase, "--config", config], backend=tcav_backend) == 0, phase
    run = tmp_path / "tcav" / "s1"

    units = [read_json(p) for p in (run / "units").glob("*.json")]
    searches = [u["observed_search"] for u in units if u["observed_search"]]
    assert searches, "observed items should trigger the unrelated-failure search"
    verified = [t for s in searches for t in s["verified"]]
    assert verified and all(t.startswith("tests/test_util.py::") for t in verified)
    for unit in units:
        for item in unit["items"]:
            if item["family"] in ("F1", "F2", "F3", "F4") and item["twin"]:
                assert "test_util.py" in json.dumps(item["twin"])
                assert "calc" not in str(item["twin"].get("claim"))

    report = read_json(run / "report.json")
    assert report["twin_yield"]["F1"]["ok"] >= 1 and report["twin_yield"]["F2"]["ok"] >= 1
    assert all(report["twin_yield"][f]["yield"] == 1.0 for f in ("F5", "F6", "F7"))
    assert report["kstep"]["n_units"] >= 1
    assert "acceptance" in report["selector"] and (run / "selector" / "model.json").exists()
    arms = report["T7_evaluate"]["arms"]
    assert set(arms) == {"TCAV", "ALL", "NONE", "RANDOM_SAME_SIZE"}
    assert set(report["T7_evaluate"]["TCAV_vs"]) == {"ALL", "NONE", "RANDOM_SAME_SIZE"}
    kstep = read_json(next((run / "kstep").glob("*/*/*.json")))
    assert kstep["steps"] <= 3 and "delta_f2p" in kstep


def test_criterion_mode_joins_v4_branches(tmp_path, v4_run, tcav_backend):
    v4_config, cfg = v4_run
    v4_dir = cfg.run_dir
    keys = sorted(p.stem for p in (v4_dir / "checkpoints").glob("*.json"))
    plan, rows = [], []
    for n, key in enumerate(keys):
        items = read_json(v4_dir / "checkpoints" / f"{key}.json")["items"]
        f5 = next(i for i in items if i["family"] == "F5")
        f6 = next(i for i in items if i["family"] == "F6")
        plan.append({"key": key, "top": {**f5, "aev_single": 0.5 + n},
                     "bottom": {**f6, "aev_single": -0.5 - n}})
        for arm in ("NONE", "TOP", "BOTTOM", "ALL"):
            for seed in (100, 101):
                status = "resolved" if (arm == "TOP" and seed == 100) else "unresolved"
                rows.append({"checkpoint_key": key, "arm": arm, "seed": seed,
                             "grade": {"status": status, "fail_to_pass": {"t": "PASSED"
                                       if status == "resolved" else "FAILED"}}})
    (v4_dir / "validate_plan.json").write_text(json.dumps(plan))
    (v4_dir / "validate.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    config = _config(tmp_path, v4_config, tcav_id="crit", select={"mode": "validation"})
    for phase in ("relevance", "twins", "sample", "report"):
        assert main([phase, "--config", config], backend=tcav_backend) == 0, phase
    run = tmp_path / "tcav" / "crit"
    unit = read_json(next((run / "units").glob("*.json")))
    assert {i["arm"] for i in unit["items"] if i["sampled"]} == {"TOP", "BOTTOM"}
    assert unit["set"] is not None and len(unit["set"]["real"]) == len(unit["items"])
    t5 = read_json(run / "report.json")["T5_criterion"]
    assert t5["label"] == "T5 (secondary)"
    assert t5["n_units"] + sum(t5["dropped"].values()) == 3 * len(keys)


def test_branch_outcomes_pair_seeds_against_none():
    rows = [{"checkpoint_key": "k", "arm": a, "seed": s,
             "grade": {"status": st, "fail_to_pass": {"t": "PASSED" if st == "resolved"
                                                      else "FAILED"}}}
            for a, s, st in [("NONE", 1, "unresolved"), ("NONE", 2, "unresolved"),
                             ("TOP", 1, "resolved"), ("TOP", 2, "unresolved"),
                             ("TOP", 3, "resolved")]]
    out = branch_outcomes(rows)
    assert out[("k", "TOP")]["resolved"] == 0.5  # seed 3 has no NONE pair
    assert out[("k", "TOP")]["per_seed"] == [1.0, 0.0]


def test_criterion_compares_rhos_on_the_same_units():
    from veritas.tcav.config import TcavConfig

    cfg = TcavConfig.model_validate({"tcav_id": "x", "source": {"config": "x"},
                                     "analysis": {"n_boot": 200}})
    units, outcomes = [], {}
    for i in range(12):
        units.append({"checkpoint_key": f"k{i}", "task_id": f"t{i % 6}", "arm": "TOP",
                      "information": i / 12, "presence": 0.0, "aev": (i * 7) % 12})
        outcomes[(f"k{i}", "TOP")] = {"resolved": i / 12, "f2p": None, "per_seed": [i, i]}
    units.append({"checkpoint_key": "gone", "task_id": "t0", "arm": "TOP", "information": None,
                  "presence": None, "aev": 1.0})
    outcomes[("gone", "TOP")] = {"resolved": 0.0, "f2p": None, "per_seed": [0, 0]}
    out = criterion(cfg, units, outcomes)
    assert out["dropped"] == {"no_twin_or_samples": 1}
    assert out["resolved"]["information"]["rho_tcav"] > 0.99
    assert out["resolved"]["information"]["rho_aev"] < 0.99


def test_selector_ridge_recovers_a_linear_signal_and_threshold():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(60, len(COLUMNS)))
    y = 0.8 * X[:, 0] - 0.2
    model = fit(X, y, ridge=0.01)
    assert np.corrcoef(predict(model, X), y)[0, 1] > 0.99
    assert predict(model, X[:3], alpha=1.0).shape == (3,)
    pred = np.array([0.1, 0.5, 0.9])
    assert choose_threshold(pred, np.array([-1.0, 0.5, 0.5])) == 0.5
    assert choose_threshold(pred, np.array([-1.0, -1.0, -1.0])) > 0.9  # deliver nothing


def test_format_gate_and_own_paraphrases_for_a_new_agent(tmp_path, v4_run, tcav_backend):
    """A new agent has no v4 scorer run: the gate runs bare smoke rollouts, and the twins phase
    writes PARA paraphrases with the v4 procedure into the TCAV run dir."""
    v4_config, _ = v4_run
    config = _config(tmp_path, v4_config, tcav_id="new-agent",
                     twins={"generate_paraphrases": True},
                     format_gate={"n_tasks": 2, "splits": ["train"], "min_resolved": 0,
                                  "max_error_share": 1.0})
    assert main(["format-gate", "--config", config], backend=tcav_backend) == 0
    run = tmp_path / "tcav" / "new-agent"
    gate = read_json(run / "format_gate.json")
    assert gate["n_tasks"] >= 1 and gate["turns"] > 0 and gate["malformed_share"] is not None
    for phase in ("relevance", "twins"):
        assert main([phase, "--config", config], backend=tcav_backend) == 0, phase
    assert list((run / "paraphrases").glob("*.json"))


def test_turn_counts_flags_only_harness_format_replies():
    from veritas.openhands import NO_CALL_REPLY
    from veritas.tcav.formatgate import turn_counts

    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"},
                {"role": "assistant", "content": "no call"},
                {"role": "user", "content": NO_CALL_REPLY},
                {"role": "assistant", "content": "<function=think>"},
                {"role": "user", "content": "EXECUTION RESULT of [think]:"}]
    assert turn_counts(messages) == (2, 1)
