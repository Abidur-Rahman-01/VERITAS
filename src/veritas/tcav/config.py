"""TCAV configuration.

A TCAV run reads one v4-style study (its run directory is found through the v4 config file, as
the v4 pipeline finds it) and writes only to ``<root>/<tcav_id>/``. The agent model is a
``BackendConfig``: by default the source study's own backend (on-policy), or any other backend
given here, e.g. a different local model or an OpenAI-compatible API, without code changes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from ..config import BackendConfig
from ..util import sha256_json

CONDITIONS = ("NONE", "REAL", "TWIN", "PARA", "L3", "L2", "L1")
ITEM_CONDITIONS = ("REAL", "TWIN", "PARA")
LADDER_CONDITIONS = ("L3", "L2", "L1")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceConfig(Strict):
    # The v4-style study config whose run directory holds the checkpoint exports.
    config: str
    # Only for a host where that run directory was copied elsewhere.
    run_dir: str | None = None
    # The v4 scorer config whose run directory holds the paraphrase cache (PARA condition).
    scorer_config: str | None = None


class SelectConfig(Strict):
    splits: list[str] = Field(default_factory=lambda: ["train", "dev"])
    families: list[str] = Field(default_factory=lambda: ["F5", "F6"])
    n_checkpoints: int = 25
    max_items: int = 50
    seed: int = 0


class SamplingConfig(Strict):
    n_samples: int = 16
    seed_base: int = 7000
    max_turns: int = 3
    max_new_tokens: int = 1536
    conditions: list[Literal["NONE", "REAL", "TWIN", "PARA", "L3", "L2", "L1"]] = Field(
        default_factory=lambda: list(CONDITIONS))


class TwinConfig(Strict):
    length_tolerance: float = 0.10
    rewrite_max_new_tokens: int = 400


class RelevanceConfig(Strict):
    coverage: bool = True
    coverage_timeout: int = 900


class AnalysisConfig(Strict):
    n_boot: int = 5000
    ceiling: float = 0.8
    seed: int = 0


class TcavConfig(Strict):
    tcav_id: str
    root: str = "runs/tcav"
    source: SourceConfig
    # None: the source study's backend (the agent that produced the checkpoints).
    backend: BackendConfig | None = None
    # Field-by-field overrides of the source study's server section (tokenizer path, chat
    # template, context limit), e.g. {model_path: /data/models/SWE-Lego-Qwen3-8B} when the
    # weights live elsewhere on this host. Fields not named keep the source's values.
    server_overrides: dict = Field(default_factory=dict)
    # "backend": the model's own tokenizer (vLLM /tokenize or the HF server); "chars": len/4, for
    # API models without a tokenize endpoint. Used for the packet cap and twin length checks.
    token_counter: Literal["backend", "chars"] = "backend"
    select: SelectConfig = Field(default_factory=SelectConfig)
    sampling: SamplingConfig = Field(default_factory=SamplingConfig)
    twins: TwinConfig = Field(default_factory=TwinConfig)
    relevance: RelevanceConfig = Field(default_factory=RelevanceConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)

    @property
    def run_dir(self) -> Path:
        return Path(self.root) / self.tcav_id

    def digest(self) -> str:
        return sha256_json(self.model_dump(mode="json"))


def load_tcav_config(path: str | Path) -> TcavConfig:
    with open(path, encoding="utf-8") as handle:
        return TcavConfig.model_validate(yaml.safe_load(handle) or {})
