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


def test_selector_runtime_inputs_are_runtime_legal():
    """The selector's features are the v4 runtime-legal columns; its policy reads only the
    harness context, never TCAV run files or the outcome plane."""
    import inspect

    from veritas.features import OUTCOME_PLANE_WORDS
    from veritas.tcav.selector import COLUMNS, RandomSameSizeAsTcav, TcavPolicy

    assert not [c for c in COLUMNS if any(w in c.lower() for w in OUTCOME_PLANE_WORDS)]
    for cls in (TcavPolicy, RandomSameSizeAsTcav):
        source = inspect.getsource(cls).split('"""', 2)[-1]  # code after the docstring
        body = source.replace("def load(", "#").split("def scores", 1)[-1]
        assert not OUTCOME_PLANE.findall(body), cls.__name__
        assert "units" not in body and "information" not in body, cls.__name__
