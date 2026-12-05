"""Gold-location ladder (N2), the second placebo draw and placebo x format cell (N1), and the
instrument-sensitivity branch arms (N3): unit tests with known answers, then end to end on the
fake study."""

from test_variants import config

from veritas.evidence import EvidenceItem, render_item
from veritas.ladder import LADDER_CLAIM, gold_location, opened_files, wrong_file
from veritas.study import Study
from veritas.util import read_json
from veritas.variants import VariantScorer, choose_donor, load_variant

BASE = "import os\n\n\nclass Calc:\n    def add(self, a, b):\n        x = 1\n        return a - b\n"
PATCH_HEADER = """diff --git a/pkg/calc.py b/pkg/calc.py
--- a/pkg/calc.py
+++ b/pkg/calc.py
@@ -5,3 +5,3 @@ class Calc:
     def add(self, a, b):
         x = 1
-        return a - b
+        return a + b
diff --git a/tests/test_calc.py b/tests/test_calc.py
--- a/tests/test_calc.py
+++ b/tests/test_calc.py
@@ -1 +1,2 @@
 x
+y
"""


def test_gold_location_uses_changed_lines_and_symbol():
    loc = gold_location(PATCH_HEADER, {"pkg/calc.py": BASE})
    # hunk header names the class; the changed base line is 7
    assert loc == {"path": "pkg/calc.py", "symbol": "Calc", "lines": [7, 7]}
    # without a header symbol, the nearest def/class above the change in the base file is used
    no_header = PATCH_HEADER.replace("@@ -5,3 +5,3 @@ class Calc:", "@@ -5,3 +5,3 @@")
    loc = gold_location(no_header, {"pkg/calc.py": BASE})
    assert loc["symbol"] == "add" and loc["lines"] == [7, 7]


def test_wrong_file_prefers_last_opened_existing_non_gold_source():
    msgs = [{"role": "assistant", "content": "<parameter=path>/workspace/org__repo/pkg/a.py"
             "</parameter>"},
            {"role": "user", "content": "<parameter=path>pkg/ignored.py</parameter>"},
            {"role": "assistant", "content": "<parameter=path>/workspace/org__repo/pkg/calc.py"
             "</parameter><parameter=path>/testbed/pkg/b.py</parameter>"
             "<parameter=path>/workspace/org__repo/reproduce.py</parameter>"
             "<parameter=path>/workspace/org__repo/tests/test_x.py</parameter>"}]
    assert opened_files(msgs) == ["pkg/a.py", "pkg/calc.py", "pkg/b.py", "reproduce.py",
                                  "tests/test_x.py"]
    files = ["pkg/a.py", "pkg/b.py", "pkg/calc.py", "pkg/__init__.py", "tests/test_x.py",
             "other/z.py"]
    # reproduce.py does not exist at base, the test and the gold file are excluded
    assert wrong_file(msgs, ["pkg/calc.py"], files, "s") == ("pkg/b.py", "opened")
    path, how = wrong_file([], ["pkg/calc.py"], files, "s")
    assert how == "sibling:directory" and path in ("pkg/a.py", "pkg/b.py")
    assert wrong_file([], ["pkg/calc.py"], ["pkg/calc.py", "other/z.py"], "s") == (
        "other/z.py", "sibling:repository")


def test_second_placebo_draw_is_independent_of_the_first():
    donors = [(f"t{i}", {"family": "F5", "evidence_id": f"d{i}"}) for i in range(6)]
    item = {"family": "F5", "evidence_id": "x"}
    first = choose_donor(item, "t0", lambda t: t, donors)
    second = choose_donor(item, "t0", lambda t: t, donors, salt="placebo-draw-2",
                          exclude=(first["evidence_id"],))
    assert first and second and first["evidence_id"] != second["evidence_id"]
    assert "t0" not in (first["evidence_id"], second["evidence_id"])


def _collected(tmp_path, dataset, fake_backend):
    # the fixture repositories hold one source file; L1 needs another one to point at
    for repo in (tmp_path / "repos").iterdir():
        (repo / "helpers.py").write_text("def double(x):\n    return 2 * x\n")
    a = Study(config(tmp_path, dataset, "actor-a"), backend=fake_backend)
    a.prepare()
    a.validate_gold()
    a.make_split()
    assert a.collect()["failed"] == 0
    assert a.label()["failed"] == 0
    return a


def test_ladder_and_controls_end_to_end(tmp_path, dataset, fake_backend):
    a = _collected(tmp_path, dataset, fake_backend)
    scorer = Study(config(tmp_path, dataset, "actor-a-scorer"), backend=fake_backend)
    for variant in ("ladder", "placebo_crosstask", "placebo_crosstask_format",
                    "placebo_crosstask_2"):
        out = VariantScorer(scorer, a.dir, variant).run()
        assert out["failed"] == 0 and out["ran"] > 0, (variant, out)
    ladder = load_variant(scorer.dir, "actor-a", "ladder")
    assert ladder
    for res in ladder.values():
        cards = {k: EvidenceItem.model_validate(v) for k, v in res["cards"].items()}
        assert {"L1", "L2", "L3"} <= set(cards)
        # identical card text except the location line
        bodies = {k: render_item(1, c).replace(f"Location: {c.location}", "")
                  for k, c in cards.items() if k != "L0"}
        assert len(set(bodies.values())) == 1 and all(c.claim == LADDER_CLAIM for k, c in
                                                      cards.items() if k != "L0")
        assert cards["L2"].location == "calc.py" and cards["L3"].location.startswith("calc.py")
        assert cards["L1"].location != "calc.py" and cards["L1"].family == "F5"
        rows = {r["key"]: r for r in res["rows"] if r["kind"] == "ladder"}
        assert all(rows[k]["aev_ll"] is not None and rows[k]["aev_gold"] is not None
                   for k in ("L1", "L2", "L3"))
        assert res["gold"]["path"] == "calc.py"
    # the second draw never repeats the first donor; the format cell uses the first donor
    p1 = {(k, m["evidence_id"]): m for k, r in load_variant(scorer.dir, "actor-a",
          "placebo_crosstask").items() for m in r["items"]}
    pf = {(k, m["evidence_id"]): m for k, r in load_variant(scorer.dir, "actor-a",
          "placebo_crosstask_format").items() for m in r["items"]}
    p2 = [m for r in load_variant(scorer.dir, "actor-a", "placebo_crosstask_2").values()
          for m in r["items"]]
    assert all(pf[k].get("donor_id") == m.get("donor_id") for k, m in p1.items())
    assert all(m["excluded"] or m["donor_id"] != m["first_donor_id"] for m in p2)

    # another actor reuses the cards: identical rendered text
    other = Study(config(tmp_path, dataset, "actor-b-scorer"), backend=fake_backend)
    cards_dir = scorer.dir / "variants" / "actor-a" / "ladder"
    assert VariantScorer(other, a.dir, "ladder", cards_dir=cards_dir).run()["failed"] == 0
    for key, res in load_variant(other.dir, "actor-a", "ladder").items():
        assert res["cards"] == ladder[key]["cards"]
        assert [r["text_sha256"] for r in res["rows"]] == [
            r["text_sha256"] for r in ladder[key]["rows"]]

    # N3: the control arms deliver exactly the L3 / L1 card at every validated checkpoint
    assert a.validate()["failed"] == 0
    out = a.validate_controls(str(cards_dir))
    assert out["failed"] == 0 and out["ran"] > 0
    rows = a.rows("validate_controls.jsonl")
    plan = read_json(a.dir / "validate_plan.json")
    assert len(rows) == len(plan) * 2 * a.cfg.validate_.seeds_per_arm
    for r in rows:
        card = ladder[r["checkpoint_key"]]["cards"][r["card_level"]]
        assert r["delivered"] == [card["evidence_id"]]
        assert r["arm"] in ("GOLD_HINT", "WRONG_HINT")
    # the original branches are untouched
    assert {r["arm"] for r in a.rows("validate.jsonl")} == {"NONE", "TOP", "BOTTOM", "ALL"}
