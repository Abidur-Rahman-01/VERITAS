"""Where TCAV reads (the v4 run directory, read-only) and writes (its own run directory)."""

from __future__ import annotations

from pathlib import Path

from ..backend import Backend, make_backend
from ..config import ServerConfig, StudyConfig, load_config
from ..ledger import Ledger
from ..tasks import Task
from ..util import atomic_write_json, read_json, read_jsonl
from .config import TcavConfig


class Source:
    """A v4-style study run directory, opened read-only."""

    def __init__(self, cfg: TcavConfig):
        self.study_cfg: StudyConfig = load_config(cfg.source.config)
        self.run_dir = Path(cfg.source.run_dir) if cfg.source.run_dir else self.study_cfg.run_dir
        self.resolved_from = "source.run_dir" if cfg.source.run_dir else "source.config"
        self.scorer_dir: Path | None = None
        if cfg.source.scorer_config:
            self.scorer_dir = load_config(cfg.source.scorer_config).run_dir
        self._tasks: dict[str, Task] | None = None

    def tasks(self) -> dict[str, Task]:
        if self._tasks is None:
            path = self.run_dir / "tasks.jsonl"
            self._tasks = {r["instance_id"]: Task.model_validate(r) for r in read_jsonl(path)}
        return self._tasks

    def split(self) -> dict[str, str]:
        return read_json(self.run_dir / "split.json")["tasks"]

    def checkpoint_keys(self, splits: list[str]) -> list[str]:
        folder = self.run_dir / "checkpoints"
        if not folder.exists():
            return []
        split = self.split()
        return [p.stem for p in sorted(folder.glob("*.json"))
                if split.get(p.stem.rsplit("__", 2)[0]) in splits]

    def export(self, key: str) -> dict:
        return read_json(self.run_dir / "checkpoints" / f"{key}.json")

    def labels(self, key: str) -> dict | None:
        path = self.run_dir / "labels" / f"{key}.json"
        return read_json(path) if path.exists() else None

    def validation_plan(self) -> list[dict]:
        """The v4 RQ2 plan: [{key, top, bottom}] with labelled TOP/BOTTOM item rows."""
        return read_json(self.run_dir / "validate_plan.json")

    def validate_rows(self) -> list[dict]:
        """The executed v4 validation branches (arm, seed, grade) per checkpoint."""
        path = self.run_dir / "validate.jsonl"
        return list(read_jsonl(path)) if path.exists() else []

    def paraphrase(self, item: dict) -> dict | None:
        """The v4 paraphrase of ``item`` (scorer cache), or None if absent or not accepted."""
        if self.scorer_dir is None:
            return None
        path = self.scorer_dir / "variants" / "_paraphrases" / f"{item['evidence_id']}.json"
        if not path.exists():
            return None
        fields = read_json(path).get("fields") or {}
        if not fields or not all(f.get("ok") for f in fields.values()):
            return None
        new = dict(item)
        for name, f in fields.items():
            new[name] = f["rewritten"]
        return new


class Store:
    """The TCAV run directory. Refuses to reuse a directory made with another configuration."""

    def __init__(self, cfg: TcavConfig):
        self.cfg = cfg
        self.dir = cfg.run_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / "config.json"
        if path.exists():
            if read_json(path)["sha256"] != cfg.digest():
                raise RuntimeError(f"{path} was created with a different configuration; "
                                   "use a new tcav_id")
        else:
            atomic_write_json(path, {"sha256": cfg.digest(), "config": cfg.model_dump(mode="json")})
        self.ledger = Ledger(self.dir / "ledger.jsonl")

    def path(self, *parts: str) -> Path:
        target = self.dir.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        return target


def make_agent_backend(cfg: TcavConfig, source: Source) -> Backend:
    """The agent under study, built only through the generic factory (any configured kind)."""
    return make_backend(cfg.backend or source.study_cfg.backend, server_config(cfg, source))


def server_config(cfg: TcavConfig, source: Source) -> ServerConfig:
    base = source.study_cfg.server.model_dump(mode="json")
    return ServerConfig.model_validate({**base, **cfg.server_overrides})


def token_counter(cfg: TcavConfig, backend: Backend):
    """Cached token counter; ``chars`` (len/4) for API models without a tokenize endpoint."""
    cache: dict[str, int] = {}

    def count(text: str) -> int:
        if text not in cache:
            cache[text] = (max(1, (len(text) + 3) // 4) if cfg.token_counter == "chars"
                           else backend.count_tokens(text))
        return cache[text]

    return count
