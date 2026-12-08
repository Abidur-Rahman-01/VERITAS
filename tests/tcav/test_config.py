import pytest
import yaml

from veritas.config import load_config
from veritas.tcav.config import TcavConfig
from veritas.tcav.store import Source, Store, token_counter


def _v4_config(tmp_path, study_id="v4x"):
    path = tmp_path / f"{study_id}.yaml"
    path.write_text(yaml.safe_dump({"study_id": study_id, "root": str(tmp_path / "runs"),
                                    "backend": {"kind": "hf_server", "model": "actor"}}))
    return path


def _cfg(tmp_path, **extra):
    raw = {"tcav_id": "t", "root": str(tmp_path / "tcav"),
           "source": {"config": str(_v4_config(tmp_path))}, **extra}
    return TcavConfig.model_validate(raw)


def test_run_dir_resolves_through_v4_config(tmp_path):
    cfg = _cfg(tmp_path)
    source = Source(cfg)
    assert source.run_dir == load_config(cfg.source.config).run_dir
    assert source.resolved_from == "source.config"


def test_run_dir_override(tmp_path):
    cfg = _cfg(tmp_path)
    cfg = cfg.model_copy(update={"source": cfg.source.model_copy(
        update={"run_dir": str(tmp_path / "copied")})})
    source = Source(cfg)
    assert source.run_dir == tmp_path / "copied"
    assert source.resolved_from == "source.run_dir"


def test_backend_defaults_to_source_and_can_be_overridden(tmp_path):
    assert _cfg(tmp_path).backend is None  # -> the source study's own agent
    cfg = _cfg(tmp_path, backend={"kind": "openai", "base_url": "https://api.example",
                                  "model": "frontier-x", "api_key_env": "KEY"},
               token_counter="chars")
    assert cfg.backend.kind == "openai" and cfg.backend.model == "frontier-x"
    count = token_counter(cfg, backend=None)
    assert count("abcdefgh") == 2


def test_changed_config_refuses_existing_run_dir(tmp_path):
    Store(_cfg(tmp_path))
    Store(_cfg(tmp_path))  # same config: fine
    with pytest.raises(RuntimeError, match="different configuration"):
        Store(_cfg(tmp_path, sampling={"n_samples": 4}))


def test_server_overrides_keep_unnamed_source_fields(tmp_path):
    from veritas.tcav.store import server_config

    cfg = _cfg(tmp_path, server_overrides={"model_path": "/data/models/x"})
    source = Source(cfg)
    server = server_config(cfg, source)
    assert server.model_path == "/data/models/x"
    assert server.max_context_tokens == source.study_cfg.server.max_context_tokens
    with pytest.raises(ValueError):
        server_config(_cfg(tmp_path, server_overrides={"no_such_field": 1}), source)
