"""Fix-plan analyses (C1-C9, N1-N6; docs/PREREG_ADDENDUM_2026-12-05.md): each function on a
small synthetic run whose answer is known by construction."""

import json
import math

import numpy as np
import pytest

from veritas import extended as ex


def _write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


def make_run(tmp_path, tasks, name="run"):
    """A run directory with the files ``extended.Table`` reads; every task in the train split."""
    run = tmp_path / name
    _write(run / "config.json", {"config": {"study_id": name}})
    _write(run / "split.json", {"tasks": {t: "train" for t in tasks}})
    (run / "tasks.jsonl").write_text("".join(
        json.dumps({"instance_id": t, "repo": f"org/r{i % 5}", "gold_patch":
                    f"diff --git a/src/f{i}.py b/src/f{i}.py\n"}) + "\n"
        for i, t in enumerate(tasks)))
    return run


def table_with(tmp_path, columns: dict[str, dict], families=None):
    keys = {k for col in columns.values() for k in col}
    tasks = sorted({ex._task(k[0]) for k in keys})
    t = ex.Table(make_run(tmp_path, tasks))
    for name, col in columns.items():
        for (ckpt, eid), v in col.items():
            t._put(name, ckpt, eid, v)
    for k in keys:
        t.family[k] = (families or {}).get(k, "F5")
    return t


def test_rin_is_monotone_and_centred():
    z = ex.rin([3.0, -1.0, 10.0, 2.0])
    assert list(np.argsort(z)) == [1, 3, 0, 2]
    assert abs(z.sum()) < 1e-12


def synthetic_components(n_ckpt=600, seed=0):
    """X = R + S + F + e with Var R = 0.4, S = 0.2, F = 0.1, e = 0.3 (Var X = 1)."""
    rng = np.random.default_rng(seed)
    cols = {n: {} for n in ("actor1", "actor1:format", "actor1:paraphrase",
                            "actor1:placebo_crosstask", "actor1:placebo_crosstask_format",
                            "actor1:placebo_crosstask_2")}
    g = lambda v: rng.normal(0, math.sqrt(v))  # noqa: E731
    for c in range(n_ckpt):
        ckpt = f"org__t{c % 150}-1__10__{c}"
        for item in range(2):
            key = (ckpt, f"ev{item}")
            r = g(0.4) if item == 0 else r  # noqa: F821 - one receptiveness per checkpoint
            s, fa = g(0.2), g(0.1)
            cols["actor1"][key] = r + s + fa + g(0.3)
            cols["actor1:paraphrase"][key] = r + s + fa + g(0.3)
            cols["actor1:format"][key] = r + s + g(0.1) + g(0.3)
            cols["actor1:placebo_crosstask"][key] = r + g(0.2) + g(0.1) + g(0.3)
            cols["actor1:placebo_crosstask_format"][key] = r + g(0.2) + g(0.1) + g(0.3)
            cols["actor1:placebo_crosstask_2"][key] = r + g(0.2) + g(0.1) + g(0.3)
    return cols


def test_n1_recovers_known_components(tmp_path):
    t = table_with(tmp_path, synthetic_components())
    res = ex.n1_components(t, scale="raw")
    for k, want in (("R", 0.4), ("R_format", 0.4), ("S", 0.2), ("F", 0.1), ("noise", 0.3),
                    ("r_placebo", 0.4)):
        assert abs(res[k] - want) < 0.07, (k, res[k])
        lo, hi = res[f"{k}_ci95"]
        assert lo <= res[k] <= hi
    assert res["reading"] == "c"  # S > 0 but smaller than R
    # C1 confounds content with card format: its "content" is S + F
    c1 = ex.c1_decomposition(t, scale="raw")
    assert abs(c1["checkpoint"] - 0.4) < 0.07 and abs(c1["content"] - 0.3) < 0.07
    assert abs(c1["residual"] - 0.3) < 0.07


def test_n1_reading_without_content(tmp_path):
    cols = synthetic_components()
    # remove format-invariant content: X_B shares nothing with X beyond receptiveness
    for k in cols["actor1:format"]:
        cols["actor1:format"][k] = cols["actor1:placebo_crosstask_format"][k] + 0.0
    res = ex.n1_components(table_with(tmp_path, cols), scale="raw")
    assert res["reading"] in ("a", "b") and res["S_ci95"][0] <= 0


def _label(ckpt, families, subsets, items, refs=("gold",)):
    rows = [{"kind": "family_subset", "key": list(k), "aev_ll": v,
             "logprobs": {r: -10.0 - v for r in refs}} for k, v in subsets.items()]
    best = max(subsets, key=lambda s: (subsets[s], -len(s)))
    return {"checkpoint_key": ckpt, "families": families, "references": list(refs),
            "rows": rows, "items": items, "summary": {"best_subset": list(best)}}


def test_h1b_noise_null(tmp_path):
    tasks = [f"org__t{i}-1" for i in range(40)]
    run = make_run(tmp_path, tasks)
    t = ex.Table(run)
    rng = np.random.default_rng(1)
    for i, task in enumerate(tasks):
        key = f"{task}__10__1"
        if i % 2:  # a proper subset wins by far more than the noise
            subsets = {(): 0.0, ("F5",): 1.0, ("F6",): 0.1, ("F5", "F6"): 0.2}
        else:      # the full set wins by far
            subsets = {(): 0.0, ("F5",): 0.1, ("F6",): 0.1, ("F5", "F6"): 1.0}
        _write(run / "labels" / f"{key}.json", _label(key, ["F5", "F6"], subsets, []))
        order = [{"kind": "family_subset", "key": list(k), "aev_ll": v + rng.normal(0, 0.01)}
                 for k, v in subsets.items()]
        _write(tmp_path / "sc" / "order" / f"{key}.json", {"rows": order})
    res = ex.h1b_noise_null(run, t, tmp_path / "sc" / "order", n_null=200)
    assert res["observed"] == 0.5 and res["noise_aware_share"] == 0.5
    assert res["sigma_set"] < 0.02
    # exchangeable null: with tiny noise one of the three non-empty subsets wins at random, so
    # a proper subset wins 2/3 of the time -- more often than observed here
    assert abs(res["null_mean"] - 2 / 3) < 0.05 and res["p_null_ge_observed"] > 0.9
    # ... but half the checkpoints have a proper subset ahead of the full set beyond the noise
    assert res["holds_beyond_noise"] and res["noise_aware_ci95"][0] > 0


def test_gold_only_harm_and_own_rollout_split(tmp_path):
    run = make_run(tmp_path, ["org__a-1", "org__b-1"])
    (run / "collect.jsonl").write_text(
        json.dumps({"task_id": "org__a-1", "seed": 10, "grade": {"status": "resolved"}}) + "\n"
        + json.dumps({"task_id": "org__b-1", "seed": 10, "grade": {"status": "unresolved"}}))
    for task, gold_delta, all_value in (("org__a-1", -1.0, 0.5), ("org__b-1", 2.0, 0.5)):
        key = f"{task}__10__1"
        rows = [{"kind": "family_subset", "key": [], "aev_ll": 0.0,
                 "logprobs": {"gold": -50.0, "rollout:x": -40.0}},
                {"kind": "family_subset", "key": ["F5"], "aev_ll": all_value,
                 "logprobs": {"gold": -50.0 + gold_delta, "rollout:x": -30.0}}]
        _write(run / "labels" / f"{key}.json", {
            "checkpoint_key": key, "families": ["F5"], "references": ["gold", "rollout:x"],
            "rows": rows, "items": [{"evidence_id": "e", "family": "F5",
                                     "aev_single": all_value}]})
    res = ex.gold_only_harm(run)
    assert res["all"]["n"] == 2 and res["all"]["harm_gold"] == 0.5
    assert res["all"]["harm_all_passing"] == 0.0
    assert res["own_rollout_resolved"]["harm_gold"] == 1.0
    assert res["own_rollout_unresolved"]["harm_gold"] == 0.0


def _grade(resolved, f2p):
    return {"status": "resolved" if resolved else "unresolved",
            "fail_to_pass": {"t": "PASSED" if f2p else "FAILED"}}


def test_outcome_reliability_identical_halves(tmp_path):
    run = make_run(tmp_path, [f"org__t{i}-1" for i in range(12)])
    rows = []
    for i in range(12):
        key = f"org__t{i}-1__10__1"
        for seed in (1000, 1001):
            rows.append({"checkpoint_key": key, "arm": "NONE", "seed": seed,
                         "grade": _grade(False, False)})
            rows.append({"checkpoint_key": key, "arm": "TOP", "seed": seed,
                         "grade": _grade(i % 2 == 0, i % 3 == 0)})
    (run / "validate.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    res = ex.outcome_reliability(run, {"paraphrase": 0.81, "format": 0.54})
    assert res["resolved"]["split_half_r"] == pytest.approx(1.0)
    assert res["resolved"]["r_y"] == pytest.approx(1.0)
    assert res["resolved"]["ceiling_paraphrase"] == pytest.approx(math.sqrt(0.81))
    assert res["f2p"]["ceiling_format"] == pytest.approx(math.sqrt(0.54))


def _ladder(values: dict[str, float], real=None):
    rows = [{"kind": "ladder", "key": k, "aev_ll": v, "aev_gold": v} for k, v in values.items()]
    if real is not None:
        rows.append({"kind": "real_f5", "key": "ev0", "aev_ll": real, "aev_gold": real})
    return {"rows": rows, "l0_donor": "d"}


def test_ladder_tests_known_gradient():
    lad = {f"org__t{i}-1__10__1": _ladder({"L0": 0.01 * i, "L1": 0.01 * i + 0.1,
                                           "L2": 0.01 * i + 0.3, "L3": 0.01 * i + 0.5},
                                          real=0.01 * i + 0.05) for i in range(20)}
    res = ex.ladder_tests(lad, tau_star=0.1)
    assert res["K1"]["mean"] == pytest.approx(0.5) and res["K1"]["mean_in_tau_star"] == \
        pytest.approx(5.0)
    assert res["K2"]["holds"] and res["K2"]["slope"]["mean"] == pytest.approx(0.2)
    assert res["K3"]["ratio"] == pytest.approx(0.1)
    assert res["reading"] == "content-sensitive"
    flat = {k: _ladder({"L0": 0.1, "L1": 0.1, "L2": 0.1, "L3": 0.1 + (0.01 if i % 2 else -0.01)})
            for i, k in enumerate(lad)}
    assert ex.ladder_tests(flat, tau_star=0.1)["reading"] == "content-blind"
    # the L0 re-score check compares with the existing placebo of the first real F5 item
    res = ex.ladder_tests(lad, 0.1, "aev_ll", {(k, "ev0"): 0.01 * i
                                              for i, k in enumerate(lad)})
    assert res["L0_rescore"]["max_abs_diff"] < 1e-12


def test_control_arms_detect_a_known_effect(tmp_path):
    tasks = [f"org__t{i}-1" for i in range(10)]
    run = make_run(tmp_path, tasks)
    base, ctl = [], []
    lad = {}
    for task in tasks:
        key = f"{task}__10__1"
        lad[key] = _ladder({"L1": -0.1, "L3": 0.4})
        for seed in (1000, 1001):
            base.append({"checkpoint_key": key, "arm": "NONE", "seed": seed,
                         "grade": _grade(False, False), "termination": "finished"})
            ctl.append({"checkpoint_key": key, "arm": "GOLD_HINT", "seed": seed,
                        "grade": _grade(True, True), "termination": "finished"})
            ctl.append({"checkpoint_key": key, "arm": "WRONG_HINT", "seed": seed,
                        "grade": _grade(False, False), "termination": "finished"})
    (run / "validate.jsonl").write_text("".join(json.dumps(r) + "\n" for r in base))
    (run / "validate_controls.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ctl))
    res = ex.control_arms(run, lad, [])
    gold = res["GOLD_HINT"]
    assert gold["resolved"]["difference"] == 1.0 and gold["resolved"]["mcnemar_p"] < 0.05
    assert gold["detects_effect"] and gold["f2p"]["mean_difference"] == 1.0
    assert res["WRONG_HINT"]["resolved"]["difference"] == 0.0
    assert not res["WRONG_HINT"]["detects_harm"]
    assert res["dose_response"]["d_resolved"]["spearman"] == pytest.approx(1.0)


def test_component_criterion_and_transfer(tmp_path):
    tasks = [f"org__t{i}-1" for i in range(30)]
    run = make_run(tmp_path, tasks)
    rng = np.random.default_rng(3)
    plan, points, cols = [], [], {"actor1:placebo_crosstask": {}, "actor3": {}}
    for i, task in enumerate(tasks):
        key = f"{task}__10__1"
        plan.append({"key": key, "top": {"evidence_id": "a"}, "bottom": {"evidence_id": "b"}})
        r = rng.normal()
        for eid, arm in (("a", "TOP"), ("b", "BOTTOM")):
            p_item = r + rng.normal(0, 0.1)
            pa = rng.normal()
            cols["actor1:placebo_crosstask"][(key, eid)] = p_item
            cols["actor3"][(key, eid)] = pa
            points.append({"checkpoint": key, "arm": arm, "aev_ll": p_item + pa,
                           "d_resolved": float(pa > 0), "d_f2p": pa})
    _write(run / "validate_plan.json", plan)
    t = table_with(tmp_path, cols)
    t.run = run
    res = ex.component_criterion(run, t, points)
    assert res["d_f2p"]["beta_PA"] == pytest.approx(1.0, abs=0.02)
    assert abs(res["d_f2p"]["beta_R"]) < 0.05
    tr = ex.transfer_check(run, tmp_path / "none", points, t, "actor3")
    assert tr["d_f2p"]["spearman"] == pytest.approx(1.0)


def test_gap_budget_arithmetic():
    res = ex.gap_budget(0.084, r_y=0.25, share_s=0.04, share_sf=0.16, transfer=0.5)
    rhos = [s["rho"] for s in res["steps"]]
    assert rhos == pytest.approx([1.0, 0.5, 0.2, 0.1, 0.05])
    assert res["reachable_perfect_label"] and not res["reachable_content_only"]


def test_contrast_audit(tmp_path):
    run = make_run(tmp_path, ["org__a-1", "org__b-1"])
    plan = []
    for task, gap in (("org__a-1", 0.05), ("org__b-1", 0.5)):
        key = f"{task}__10__1"
        plan.append({"key": key, "top": {"family": "F5", "aev_single": gap},
                     "bottom": {"family": "F6", "aev_single": 0.0}})
        _write(run / "labels" / f"{key}.json", {"items": [{"aev_single": 0.0},
                                                         {"aev_single": gap}]})
    _write(run / "validate_plan.json", plan)
    res = ex.contrast_audit(run, 0.145)
    assert res["share_f5_f6"] == 1.0 and res["share_gap_beyond"] == 0.5
    assert res["items_per_checkpoint"] == {"2": 2}


def test_common_items_and_observed_slice(tmp_path):
    keys = [(f"org__t{i}-1__10__1", "e") for i in range(30)]
    x = {k: float(i) for i, k in enumerate(keys)}
    cols = {"actor1": x, "actor2": {k: -v for k, v in x.items()},
            "actor3": {k: v for k, v in x.items() if k[0] != keys[0][0]},
            "actor1:placebo_crosstask": {k: v + 1 for k, v in x.items()},
            "actor1:format": x, "actor1:paraphrase": x}
    fams = {k: ("F1" if i < 10 else "F5") for i, k in enumerate(keys)}
    t = table_with(tmp_path, cols, fams)
    res = ex.cross_actor_common(t, {"actor1": "actor1", "actor2": "actor2", "actor3": "actor3"},
                                {"format": (1.0, 1.0)})
    assert res["n"] == 29
    assert res["pairs"]["actor1~actor2"]["spearman"] == pytest.approx(-1.0)
    assert res["pairs"]["actor1~actor3"]["spearman"] == pytest.approx(1.0)
    sl = ex.observed_slice(t)
    assert sl["observed"]["n"] == 10 and sl["model_written"]["n"] == 20
    assert sl["share_model_written"] == pytest.approx(20 / 30)
    assert sl["observed"]["placebo_crosstask"]["content_effect_mean"] == pytest.approx(-1.0)


def test_validity_card_reads_the_report():
    rep = {"reliability": {"actor1:format": {"spearman": 0.54}},
           "placebo": {"actor1:placebo_crosstask": {"spearman_real_placebo": 0.56,
                                                    "content_effect_mean": -0.009}},
           "cross_actor": {"actor1~actor3": {"spearman": 0.13}},
           "distributions": {"actor1": {"thresholds": [{"tau": 0.0, "harm": 0.217}]}},
           "n1": {"all": {"R": 0.5, "S": 0.01, "F": 0.2, "noise": 0.2}},
           "c4": {"resolved": {"r_y": 0.2, "ceiling_paraphrase": 0.4}},
           "n2": {"actor1": {"aev_ll": {"K1": {"mean": 0.3}, "K2": {"holds": True},
                                        "K3": {"ratio": 0.1}}}}}
    card = ex.validity_card(rep, "actor1")
    assert card["reliability_format"] == 0.54 and card["agreement_actor3"] == 0.13
    assert card["component_S"] == 0.01 and card["K1_L3_minus_L0"] == 0.3
    assert card["harm"] == 0.217 and card["ceiling_paraphrase"] == 0.4
