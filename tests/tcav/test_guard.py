"""Design rules enforced by test (spec §7.1 and §6.2):

1. No TCAV module depends on a concrete model client: backends come from the generic factory,
   so another local or API model is a configuration change.
2. Sampling never sees the outcome plane: the modules that build packets and sample actions do
   not read relevance records or the gold patch.
"""

import re
from pathlib import Path

import veritas.tcav

PACKAGE = Path(veritas.tcav.__file__).parent
CONCRETE_CLIENTS = re.compile(r"\b(HTTPBackend|OpenAIBackend|HFModel|hfserver|vllm)\b")
OUTCOME_PLANE = re.compile(r"\b(gold_patch|test_patch|fail_to_pass|relevance|covered_\w+)\b")
SAMPLING_MODULES = ("sample.py", "conditions.py")


def _code(path: Path) -> str:
    text = path.read_text()
    return re.sub(r'""".*?"""', "", text, flags=re.S)  # docstrings may describe the rule


def test_no_module_imports_a_concrete_model_client():
    offenders = [p.name for p in PACKAGE.glob("*.py") if CONCRETE_CLIENTS.search(_code(p))]
    assert offenders == []


def test_sampling_modules_never_touch_the_outcome_plane():
    offenders = {name: OUTCOME_PLANE.findall(_code(PACKAGE / name)) for name in SAMPLING_MODULES}
    assert all(not found for found in offenders.values()), offenders
