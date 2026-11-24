"""Model-opinion producers (F5-F7) with an assistant-reply prefix.

An agent-tuned actor (SWE-Lego) ignores "Reply with one JSON object" and writes analysis prose
until the token cap, so F5 almost never yields an item. With ``evidence.producer_prefix = "{"``
the reply is forced to continue a JSON object. The default ("") keeps the original behaviour.
"""

from types import SimpleNamespace

from veritas.backend import FakeBackend
from veritas.config import CostConfig, EvidenceConfig
from veritas.producers import ProducerContext, Producers

CONTINUATION = '"file": "pkg/a.py", "function": "f", "root_cause": "f drops the sign."}\nDone.'


class StubSandbox:
    sandbox_seconds = 0.0

    def exec(self, command, timeout=None):
        return SimpleNamespace(output="pkg/a.py\n", exit_code=0, seconds=0.0, timed_out=False)


def ctx():
    return ProducerContext("t", "issue text", "c1", "tree", "env", "")


def test_prefix_is_sent_and_prepended_so_the_json_parses():
    backend = FakeBackend(lambda messages, seed: CONTINUATION)
    producers = Producers(StubSandbox(), backend, EvidenceConfig(producer_prefix="{"), CostConfig())
    item, _ = producers._f5(ctx(), "")
    assert backend.last_prefix == "{"
    assert item is not None and item.location == "pkg/a.py::f"


def test_default_has_no_prefix_and_keeps_original_behaviour():
    backend = FakeBackend(lambda messages, seed: CONTINUATION)
    producers = Producers(StubSandbox(), backend, EvidenceConfig(), CostConfig())
    item, _ = producers._f5(ctx(), "")
    assert backend.last_prefix == ""
    assert item is None  # the bare continuation is not a JSON object


def test_default_prefix_leaves_the_config_digest_of_existing_runs_unchanged(tmp_path):
    from veritas.config import StudyConfig
    from veritas.util import sha256_json

    cfg = StudyConfig.model_validate({"study_id": "s", "root": str(tmp_path)})
    dump = cfg.model_dump(mode="json", by_alias=True)
    del dump["evidence"]["producer_prefix"]
    assert cfg.digest() == sha256_json(dump)
    prefixed = StudyConfig.model_validate(
        {"study_id": "s", "root": str(tmp_path), "evidence": {"producer_prefix": "{"}})
    assert prefixed.digest() != cfg.digest()
