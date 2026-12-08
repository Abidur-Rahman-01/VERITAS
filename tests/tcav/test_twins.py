from veritas.tcav.ladder import LADDER_TEMPLATE, ladder_cards
from veritas.tcav.relevance import leak_identifiers
from veritas.tcav.twins import build_twin, mentions

REL = {
    "files": ["src/calc.py"], "functions": {"src/calc.py": ["add_numbers"]},
    "hunks": {"src/calc.py": [[5, 5]]}, "covered_files": ["src/core.py"],
    "covered_functions": {"src/core.py": ["run"]}, "coverage_status": "ok",
    "repo_files": ["src/calc.py", "src/core.py", "src/fmt.py", "src/parse.py", "setup.py"],
}
FUNCTIONS = {"src/fmt.py": [("format_table", 1, 3)], "src/parse.py": [("parse_flags", 1, 4)],
             "src/calc.py": [("add_numbers", 1, 6)], "setup.py": []}
ROOTS = ["/testbed"]


def functions_of(path):
    return FUNCTIONS.get(path, [])


def count(text):
    return len(text.split())


def item(**kw):
    base = {"evidence_id": "ev-1", "family": "F5", "source": "actor-localizer",
            "basis": "model_opinion", "patch_hash": "p", "environment_hash": "e",
            "claim": "add_numbers in src/calc.py subtracts instead of adding.",
            "location": "src/calc.py::add_numbers", "affected_files": ["src/calc.py"]}
    return base | kw


def echo_rewrite(prompt):
    return prompt.split("Note:\n", 1)[1]


def test_on_target_twin_names_no_relevant_location_and_keeps_length():
    result = build_twin(item(), REL, ROOTS, functions_of, echo_rewrite, count, 0.10)
    assert result.ok, result.reason
    assert result.stratum == "on_target"
    twin = result.twin
    text = " ".join([twin["claim"], twin["location"], *twin["affected_files"]])
    assert not mentions(text, leak_identifiers(REL))
    assert twin["location"].split("::")[0] in {"src/fmt.py", "src/parse.py"}
    assert twin["evidence_id"] != "ev-1"


def test_off_target_item_naming_a_missing_file_still_gets_a_twin():
    real = item(claim="The bug is in `render` of lib/view.py.", location="lib/view.py::render",
                affected_files=["lib/view.py"])
    result = build_twin(real, REL, ROOTS, functions_of, echo_rewrite, count, 0.10)
    assert result.stratum == "off_target"
    assert result.ok, result.reason


def test_rewrite_that_leaks_a_gold_identifier_is_rejected():
    result = build_twin(item(), REL, ROOTS, functions_of,
                        lambda p: "The fault is in add_numbers, somewhere else entirely.", count,
                        0.10)
    assert not result.ok and result.reason == "leaks_relevant"


def test_rewrite_outside_length_tolerance_is_rejected():
    result = build_twin(item(), REL, ROOTS, functions_of, lambda p: "Wrong.", count, 0.10)
    assert not result.ok and result.reason == "length"


def test_f6_plan_keeps_its_step_count():
    plan = item(family="F6", source="actor-planner", claim="Suggested repair plan.", location="",
                affected_files=[], observed="1. open src/calc.py\n2. fix add_numbers()\n3. test")
    result = build_twin(plan, REL, ROOTS, functions_of, echo_rewrite, count, 0.10)
    assert result.ok, result.reason
    assert result.twin["claim"] == "Suggested repair plan."
    assert result.twin["observed"].count("\n") == 2
    bad = build_twin(plan, REL, ROOTS, functions_of,
                     lambda p: "1. open src/fmt.py\n2. fix format_table() and test", count, 0.5)
    assert not bad.ok and bad.reason == "structure"


def test_item_without_any_location_is_excluded():
    result = build_twin(item(claim="Something is off.", location="", affected_files=[]),
                        REL, ROOTS, functions_of, echo_rewrite, count, 0.10)
    assert not result.ok and result.reason == "no_location"


EXPORT = {"tree_hash": "t", "environment_hash": "e", "task_id": "task", "checkpoint_key": "k"}


def test_ladder_cards_share_the_template_and_differ_only_in_location():
    cards = ladder_cards(REL, functions_of, count, EXPORT, 0.10)
    assert set(cards) == {"L3", "L2", "L1"}
    assert cards["L3"]["location"] == "src/calc.py::add_numbers"
    assert cards["L2"]["location"] == "src/calc.py"
    assert not mentions(cards["L1"]["claim"], leak_identifiers(REL))
    for card in cards.values():
        assert card["claim"].startswith(LADDER_TEMPLATE.format(location=card["location"]))
    lengths = [count(c["claim"]) + count(c["location"]) for c in cards.values()]
    assert max(lengths) - min(lengths) <= 0.10 * max(lengths) + 1


def test_ladder_without_gold_function_is_excluded():
    rel = REL | {"functions": {"src/calc.py": []}}
    assert ladder_cards(rel, functions_of, count, EXPORT, 0.10) == "no_gold_function"
