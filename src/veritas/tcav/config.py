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
    # random: checkpoints with items of `families`, in a fixed pseudo-random order (Stages 0-1).
    # validation: the v4 RQ2 validation checkpoints (validate_plan.json) with their TOP and
    # BOTTOM items and the ALL set, for the criterion check against the v4 branches (T5).
    mode: Literal["random", "validation"] = "random"
    splits: list[str] = Field(default_factory=lambda: ["train", "dev"])
    families: list[str] = Field(default_factory=lambda: ["F5", "F6"])
    # None: every checkpoint (Stage 1 "all items"); preflight then needs at least one.
    n_checkpoints: int | None = 25
    max_items: int | None = 50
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
    # Agents without a v4 scorer run: build the PARA paraphrases here, with the v4 procedure
    # (same prompt, acceptance rule, seed and greedy decoding), cached under the TCAV run dir.
    generate_paraphrases: bool = False


class ObservedConfig(Strict):
    """F1-F4 twins: unrelated test files run per checkpoint, failing tests traced."""
    max_test_files: int = 12
    max_failures: int = 5
    trace_timeout: int = 600


class KStepConfig(Strict):
    """Short-horizon extension (spec 6.4): k agent steps after the packet, then grading."""
    n_per_stratum: int = 5
    k: int = 10
    n_samples: int = 2
    seed_base: int = 9000
    conditions: list[Literal["NONE", "REAL", "TWIN"]] = Field(
        default_factory=lambda: ["NONE", "REAL", "TWIN"])


class SelectorConfig(Strict):
    """Stage 2 selector (spec 8): ridge surrogate on runtime-legal features, LinUCB bonus."""
    ridge: float = 1.0
    alpha: float = 0.0          # exploration bonus at evaluation time (0 = greedy)
    folds: int = 5
    min_units: int = 20
    threshold: float | None = None  # None: chosen on training data (max mean information)


class EvaluateConfig(Strict):
    """T7: full rollouts on held-out tasks, selector vs baselines, same caps."""
    splits: list[str] = Field(default_factory=lambda: ["dev"])
    seeds: list[int] = Field(default_factory=lambda: [30, 31])
    arms: list[Literal["TCAV", "ALL", "NONE", "RANDOM_SAME_SIZE", "GATE"]] = Field(
        default_factory=lambda: ["TCAV", "ALL", "NONE", "RANDOM_SAME_SIZE", "GATE"])
    max_tasks: int | None = None


class FormatGateConfig(Strict):
    """Spec section 7: a new agent runs in the v4 OpenHands format only if, on a smoke sample,
    under max_error_share of its turns are malformed and at least min_resolved tasks resolve."""

    n_tasks: int = 20
    seed: int = 50
    splits: list[str] = Field(default_factory=lambda: ["train", "dev"])
    max_error_share: float = 0.05
    min_resolved: int = 4


class RelevanceConfig(Strict):
    coverage: bool = True
    coverage_timeout: int = 900


class AnalysisConfig(Strict):
    n_boot: int = 5000
    ceiling: float = 0.8
    seed: int = 0
    # Equivalence margin for T2 (spec 5): a CI inside (-delta, +delta) means "equivalent to zero".
    # On the goal-directed rate scale; fixed in the preregistration addendum.
    delta: float = 0.05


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
    observed: ObservedConfig = Field(default_factory=ObservedConfig)
    kstep: KStepConfig = Field(default_factory=KStepConfig)
    selector: SelectorConfig = Field(default_factory=SelectorConfig)
    evaluate: EvaluateConfig = Field(default_factory=EvaluateConfig)
    format_gate: FormatGateConfig = Field(default_factory=FormatGateConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)

    @property
    def run_dir(self) -> Path:
        return Path(self.root) / self.tcav_id

    def digest(self) -> str:
        return sha256_json(self.model_dump(mode="json"))


def load_tcav_config(path: str | Path) -> TcavConfig:
    with open(path, encoding="utf-8") as handle:
        return TcavConfig.model_validate(yaml.safe_load(handle) or {})
