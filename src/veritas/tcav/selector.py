"""Stage 2 selector (spec section 8): deliver an item when its predicted information effect is
high, from runtime-legal features only.

Features are the v4 runtime-legal item, state and log-probability features
(``veritas.features``; its tests forbid outcome-plane names), computed from the checkpoint view.
Target (surrogate reward): the item's next-action information effect (REAL - TWIN); where a
k-step outcome exists, the reward is that outcome, and the surrogate is calibrated to it by a
linear fit on the units that have both. Learner: ridge regression with a LinUCB-style
uncertainty bonus (alpha = 0 is greedy). Acceptance check before any rollout: on held-out
repositories, the selector must rank real items above their twins.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Callable

import numpy as np

from ..agent import CheckpointState
from ..evidence import EvidenceItem
from ..features import (
    ITEM_COLUMNS,
    LOGPROB_COLUMNS,
    STATE_COLUMNS,
    item_features,
    logprob_features,
    state_features,
)
from ..policies import Policy, PolicyContext, Selection, canonical_order
from ..stats import cluster_bootstrap, safe_spearman
from ..util import atomic_write_json, read_json, sha256_file
from .config import TcavConfig
from .store import Source, Store

COLUMNS = ITEM_COLUMNS + STATE_COLUMNS + LOGPROB_COLUMNS


def state_from_export(export: dict) -> CheckpointState:
    return CheckpointState(index=export["index"], step=export["step"],
                           tree_hash=export["tree_hash"], diff=export["diff"],
                           messages=export["messages"],
                           remaining_credits=export["remaining_credits"],
                           recent_logprobs=export.get("recent_logprobs") or [])


def feature_vector(item: EvidenceItem, state: CheckpointState, n_items: int, credit_cap: float,
                   count_tokens: Callable[[str], int]) -> list[float]:
    return (item_features(item, state, count_tokens) + state_features(state, n_items, credit_cap)
            + logprob_features(state))


def fit(X: np.ndarray, y: np.ndarray, ridge: float) -> dict:
    mean, std = X.mean(axis=0), X.std(axis=0)
    std[std == 0] = 1.0
    Z = np.hstack([np.ones((len(X), 1)), (X - mean) / std])
    A = Z.T @ Z + ridge * np.eye(Z.shape[1])
    A[0, 0] -= ridge  # do not shrink the intercept
    A_inv = np.linalg.pinv(A)
    w = A_inv @ Z.T @ y
    return {"columns": COLUMNS, "mean": mean.tolist(), "std": std.tolist(), "w": w.tolist(),
            "A_inv": A_inv.tolist(), "ridge": ridge}


def predict(model: dict, X: np.ndarray, alpha: float = 0.0) -> np.ndarray:
    Z = np.hstack([np.ones((len(X), 1)),
                   (X - np.asarray(model["mean"])) / np.asarray(model["std"])])
    value = Z @ np.asarray(model["w"])
    if alpha:
        A_inv = np.asarray(model["A_inv"])
        value = value + alpha * np.sqrt(np.einsum("ij,jk,ik->i", Z, A_inv, Z).clip(min=0))
    return value


def choose_threshold(pred: np.ndarray, target: np.ndarray) -> float:
    """The threshold that maximises the summed target of delivered items (out-of-fold)."""
    best, best_value = 0.0, 0.0
    for tau in np.unique(pred):
        value = float(target[pred >= tau].sum())
        if value > best_value:
            best, best_value = float(tau), value
    return best if best_value > 0 else float(pred.max() + 1.0)


def training_rows(cfg: TcavConfig, source: Source, store: Store, data: dict, kstep: dict,
                  count_tokens: Callable[[str], int]) -> list[dict]:
    """One row per item unit with a verified twin and an information estimate."""
    tasks = source.tasks()
    credit_cap = source.study_cfg.agent.credit_cap
    k_info = {(r["checkpoint_key"], r["evidence_id"]): r["information_delta_f2p"]
              for r in kstep.get("rows", [])}
    rows, exports, units = [], {}, {}
    for row in data["items"]:
        if row["ceiling"] or row["information"] is None:
            continue
        key = row["checkpoint_key"]
        export = exports.setdefault(key, source.export(key))
        unit = units.setdefault(key, read_json(store.dir / "units" / f"{key}.json"))
        item = next(i for i in unit["items"] if i["evidence_id"] == row["evidence_id"])
        state = state_from_export(export)
        n_items = len(export["items"])
        real = EvidenceItem.model_validate(item["real"])
        twin = EvidenceItem.model_validate(item["twin"])
        rows.append({
            "checkpoint_key": key, "task_id": row["task_id"],
            "repo": tasks[row["task_id"]].repo, "family": row["family"],
            "x_real": feature_vector(real, state, n_items, credit_cap, count_tokens),
            "x_twin": feature_vector(twin, state, n_items, credit_cap, count_tokens),
            "information": row["information"], "para_gap": row["para_gap"],
            "kstep": k_info.get((key, row["evidence_id"])),
        })
    return rows


def targets(rows: list[dict]) -> tuple[np.ndarray, dict]:
    """Surrogate reward: k-step outcome where observed, else the calibrated information effect."""
    info = np.array([r["information"] for r in rows], dtype=float)
    both = [(r["information"], r["kstep"]) for r in rows if r["kstep"] is not None]
    calibration = {"n_pairs": len(both), "slope": 1.0, "intercept": 0.0, "used": False}
    if len(both) >= 5 and np.std([a for a, _ in both]) > 0:
        slope, intercept = np.polyfit([a for a, _ in both], [b for _, b in both], 1)
        calibration.update(slope=float(slope), intercept=float(intercept), used=True)
    y = calibration["intercept"] + calibration["slope"] * info
    for i, r in enumerate(rows):
        if r["kstep"] is not None and calibration["used"]:
            y[i] = r["kstep"]
    return y, calibration


def train_selector(cfg: TcavConfig, source: Source, store: Store,
                   count_tokens: Callable[[str], int]) -> dict:
    from .analysis import collect
    from .kstep import kstep_report
    from .pipeline import select_units

    selection = select_units(cfg, source, store)
    rows = training_rows(cfg, source, store, collect(cfg, store, selection),
                         kstep_report(cfg, store), count_tokens)
    if len(rows) < cfg.selector.min_units:
        raise RuntimeError(f"{len(rows)} training units < selector.min_units "
                           f"({cfg.selector.min_units}); run Stage 1 sampling first")
    X = np.array([r["x_real"] for r in rows])
    Xt = np.array([r["x_twin"] for r in rows])
    y, calibration = targets(rows)
    repos = sorted({r["repo"] for r in rows})
    folds = max(2, min(cfg.selector.folds, len(repos)))
    fold_of = {repo: i % folds for i, repo in enumerate(repos)}
    oof, oof_twin = np.zeros(len(rows)), np.zeros(len(rows))
    for f in range(folds):
        test = np.array([fold_of[r["repo"]] == f for r in rows])
        if test.all() or not test.any():
            continue
        model = fit(X[~test], y[~test], cfg.selector.ridge)
        oof[test] = predict(model, X[test])
        oof_twin[test] = predict(model, Xt[test])
    clusters = [r["task_id"] for r in rows]
    diff = oof - oof_twin
    lo, hi = cluster_bootstrap(clusters, lambda idx: float(diff[idx].mean()),
                               cfg.analysis.n_boot, cfg.analysis.seed)
    wins = (diff > 0).astype(float)
    w_lo, w_hi = cluster_bootstrap(clusters, lambda idx: float(wins[idx].mean()),
                                   cfg.analysis.n_boot, cfg.analysis.seed)
    noise = [r["para_gap"] for r in rows if r["para_gap"] is not None]
    acceptance = {
        "mean_pred_real_minus_twin": float(diff.mean()),
        "ci95": [None if math.isnan(lo) else lo, None if math.isnan(hi) else hi],
        "share_real_ranked_above_twin": float(wins.mean()),
        "share_ci95": [None if math.isnan(w_lo) else w_lo, None if math.isnan(w_hi) else w_hi],
        "noise_floor_para_gap": float(np.mean(noise)) if noise else None,
    }
    acceptance["passed"] = bool(acceptance["share_ci95"][0] is not None
                                and acceptance["share_ci95"][0] > 0.5
                                and acceptance["ci95"][0] is not None
                                and acceptance["ci95"][0] > 0)
    model = fit(X, y, cfg.selector.ridge)
    model["threshold"] = (cfg.selector.threshold if cfg.selector.threshold is not None
                          else choose_threshold(oof, y))
    model["alpha"] = cfg.selector.alpha
    path = store.path("selector", "model.json")
    atomic_write_json(path, model)
    by_family = defaultdict(list)
    for r, p in zip(rows, oof):
        by_family[r["family"]].append(p)
    report = {
        "n_units": len(rows), "n_repositories": len(repos), "folds": folds,
        "calibration": calibration,
        "cv_spearman_pred_vs_target": safe_spearman(list(oof), list(y)),
        "acceptance": acceptance, "threshold": model["threshold"],
        "mean_oof_pred_by_family": {f: float(np.mean(v)) for f, v in by_family.items()},
        "model": str(path), "model_sha256": sha256_file(path),
    }
    atomic_write_json(store.path("selector", "report.json"), report)
    return report


class TcavPolicy(Policy):
    """Deliver items whose predicted information effect clears the trained threshold."""

    name = "TCAV"

    def __init__(self, model: dict, credit_cap: float, count_tokens: Callable[[str], int]):
        self.model = model
        self.credit_cap = credit_cap
        self.count = count_tokens

    @classmethod
    def load(cls, store: Store, credit_cap: float, count_tokens) -> "TcavPolicy":
        report = read_json(store.dir / "selector" / "report.json")
        path = store.dir / "selector" / "model.json"
        if sha256_file(path) != report["model_sha256"]:
            raise ValueError("selector model hash differs from selector/report.json")
        return cls(read_json(path), credit_cap, count_tokens)

    def scores(self, ctx: PolicyContext) -> list[float]:
        if not ctx.items:
            return []
        X = np.array([feature_vector(i, ctx.state, len(ctx.items), self.credit_cap, self.count)
                      for i in ctx.items])
        return [float(v) for v in predict(self.model, X, self.model.get("alpha", 0.0))]

    def choose(self, ctx: PolicyContext) -> list[EvidenceItem]:
        scored = zip(ctx.items, self.scores(ctx))
        return canonical_order([i for i, v in scored if v >= self.model["threshold"]])

    def select(self, ctx):
        chosen = self.choose(ctx)
        return Selection(chosen, {"threshold": self.model["threshold"],
                                  "selected": [i.evidence_id for i in chosen]})


class RandomSameSizeAsTcav(Policy):
    """As many items as the TCAV selector would deliver, chosen uniformly at random."""

    name = "RANDOM_SAME_SIZE"

    def __init__(self, tcav: TcavPolicy):
        self.tcav = tcav

    def select(self, ctx):
        k = len(self.tcav.choose(ctx))
        chosen = ctx.rng.sample(ctx.items, k) if k else []
        return Selection(canonical_order(chosen), {"k": k})
