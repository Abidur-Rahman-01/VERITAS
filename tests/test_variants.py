"""Measurement-validity variants: edit-token focus, probe column handling, out-of-sample
calibration, and every re-scoring variant end to end on the fake study."""

import json

import numpy as np

from veritas.aev import focus_spec
from veritas.backend import FakeBackend
from veritas.config import StudyConfig
from veritas.hfserver import focus_sums
from veritas.probe import crossfit_calibration, expected_calibration_error, make_classifier
from veritas.study import Study
from veritas.util import read_json
from veritas.variants import (VARIANTS, VariantScorer, choose_donor, filler_like, load_variant,
                              paraphrase_ok, render_packet_alt)


def _ref(calls):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"r{i}", "type": "function",
         "function": {"name": "str_replace_editor", "arguments": json.dumps(c)}}
        for i, c in enumerate(calls)]}


def test_focus_spec_separates_changed_lines_from_context():
    ref = _ref([{"command": "str_replace", "path": "a.py",
                 "old_str": "def f():\n    return 1\n# tail",
                 "new_str": "def f():\n    return 2\n# tail"}])
    spec = focus_spec(ref)
    assert spec["new"] == [["def f():\n    return 2\n# tail", ["def f():\n    return 2\n# tail"]]]
    assert spec["changed"] == [["def f():\n    return 2\n# tail", ["    return 2"]]]
    assert focus_spec({"role": "assistant", "tool_calls": [
        {"function": {"name": "finish", "arguments": "{}"}}]}) is None


def test_focus_sums_marks_only_covered_tokens_raw_and_json():
    text = 'X<p=old>return 1</p><p=new>return 2</p>Y'
    offsets = [(i, i + 1) for i in range(len(text))]  # one token per character
    lp = [-1.0] * len(text)
    out = focus_sums(text, offsets, lp, {"changed": [["return 2", ["2"]]],
                                         "new": [["return 2", ["return 2"]]]})
    assert out["changed"] == [-1.0, 1]
    assert out["new"] == [-8.0, 8]
    # JSON-rendered arguments: the newline is escaped in the text
    jtext = '{"new_str": "a\\nb"}'
    joff = [(i, i + 1) for i in range(len(jtext))]
    out = focus_sums(jtext, joff, [-0.5] * len(jtext), {"new": [["a\nb", ["a\nb"]]]})
    assert out["new"] == [-2.0, 4]
    assert focus_sums(text, offsets, lp, {"new": [["absent", ["absent"]]]})["new"] is None


def test_probe_keeps_dense_columns_next_to_hidden_block():
    rng = np.random.default_rng(0)
    n, dense, hidden = 120, 3, 600
    X = np.hstack([rng.normal(size=(n, dense)), rng.normal(size=(n, hidden))])
    y = (X[:, 0] > 0).astype(int)  # the label lives in a dense column only
    joint = make_classifier("logistic", X.shape[1], n, 0, n_dense=0).fit(X, y)
    split = make_classifier("logistic", X.shape[1], n, 0, n_dense=dense).fit(X, y)
    assert split.score(X, y) > 0.95
    assert split.score(X, y) >= joint.score(X, y)


def test_crossfit_calibration_is_out_of_sample():
    rng = np.random.default_rng(1)
    p = rng.uniform(size=400)
    y = rng.integers(0, 2, size=400)  # scores carry no information
    groups = [str(i % 20) for i in range(400)]
    cal = crossfit_calibration(y, p, groups)
    from sklearn.isotonic import IsotonicRegression
    in_sample = IsotonicRegression(out_of_bounds="clip").fit(p, y).predict(p)
    assert expected_calibration_error(y, in_sample) < 0.02  # the old, optimistic number
    assert expected_calibration_error(y, cal) > expected_calibration_error(y, in_sample)


def test_helpers(fake_backend):
    count = fake_backend.count_tokens
    text = "a long claim about calc.add returning the wrong value in line 3"
    filler = filler_like(text, count)
    assert filler and count(filler) <= count(text) and "calc" not in filler
    assert paraphrase_ok("calc.add fails on line 3", "On line 3, calc.add fails")
    assert not paraphrase_ok("calc.add fails on line 3", "the function fails")
    donors = [("t1", {"family": "F6", "evidence_id": "a"}), ("t2", {"family": "F6",
              "evidence_id": "b"}), ("t3", {"family": "F5", "evidence_id": "c"})]
    pick = choose_donor({"family": "F6", "evidence_id": "x"}, "t1",
                        {"t1": "r1", "t2": "r2", "t3": "r3"}.get, donors)
    assert pick["evidence_id"] == "b"
    text, ids, _ = render_packet_alt([], 3, 1500, count)
    assert ids == [] and "nothing to add" in text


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


def test_every_variant_end_to_end(tmp_path, dataset, fake_backend):
    a = Study(config(tmp_path, dataset, "actor-a"), backend=fake_backend)
    a.prepare()
    a.validate_gold()
    a.make_split()
    assert a.collect()["failed"] == 0
    assert a.label()["failed"] == 0
    scorer = Study(config(tmp_path, dataset, "actor-a-scorer"), backend=fake_backend)
    for variant in VARIANTS:
        if variant == "ladder":  # needs a second source file; tests/test_ladder.py
            continue
        out = VariantScorer(scorer, a.dir, variant).run()
        assert out["failed"] == 0 and out["ran"] > 0, (variant, out)

    # standard re-run by the same deterministic actor reproduces the original labels exactly
    std = load_variant(scorer.dir, "actor-a", "standard")
    assert std
    for key, result in std.items():
        original = {r["evidence_id"]: r["aev_single"]
                    for r in read_json(a.dir / "labels" / f"{key}.json")["items"]}
        again = {r["evidence_id"]: r["aev_single"] for r in result["items"]}
        assert again == original
    # single-item variants carry one row per original item, keyed by the original id
    for variant in ("format", "paraphrase", "placebo_crosstask", "placebo_length"):
        rows = [m for r in load_variant(scorer.dir, "actor-a", variant).values()
                for m in r["items"]]
        assert rows and all("evidence_id" in m and "excluded" in m for m in rows)
    # an item is scored only if every paraphrased field kept its identifiers, and never otherwise
    para = [m for r in load_variant(scorer.dir, "actor-a", "paraphrase").values()
            for m in r["items"]]
    for m in para:
        cache = read_json(scorer.dir / "variants" / "_paraphrases" / f"{m['evidence_id']}.json")
        fields = cache["fields"].values()
        assert m["excluded"] == (not fields or not all(f["ok"] for f in fields))
        assert m["excluded"] or m["aev_single"] is not None
    # placebo donors always come from another task
    donors = [m for r in load_variant(scorer.dir, "actor-a", "placebo_crosstask").values()
              for m in r["items"] if not m["excluded"]]
    assert donors and all(m["donor_id"] != m["evidence_id"] for m in donors)


def test_negated_scorer_flips_variant_values(tmp_path, dataset, fake_backend):
    a = Study(config(tmp_path, dataset, "actor-a"), backend=fake_backend)
    a.prepare()
    a.validate_gold()
    a.make_split()
    a.collect()
    a.label()
    negated = FakeBackend(fake_backend.policy, scorer=lambda req: -fake_backend.scorer(req))
    b = Study(config(tmp_path, dataset, "actor-b"), backend=negated)
    assert VariantScorer(b, a.dir, "standard").run()["failed"] == 0
    for key, result in load_variant(b.dir, "actor-a", "standard").items():
        original = {r["evidence_id"]: r["aev_single"]
                    for r in read_json(a.dir / "labels" / f"{key}.json")["items"]}
        for r in result["items"]:
            if original[r["evidence_id"]] is not None:
                assert abs(r["aev_single"] + original[r["evidence_id"]]) < 1e-9
