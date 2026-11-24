"""Cheap evaluations that need no extra rollouts (3-day study, 2026-11-22).

* ``self-judge``  (R9): the actor's own teacher-forced p(Yes) to "will this evidence help?",
  one shared-prefix forward pass per item; a self-report baseline for RQ3.
* ``verifier`` (P2): a SHERLOC-style patch-free quality verifier, p(Yes) that a finding is correct
  and useful, judged from the issue and the finding alone (no trajectory, no actor state).
* ``memorization``: per task, log p(gold edit | issue) vs. log p(gold edit | issue withheld) at
  the initial state; tasks whose gold edit is likely even without the issue are flagged, and
  results are re-reported on the low-memorization half (contamination control, E6-style).
* ``report``: RQ3 baselines with task-clustered bootstrap CIs on AUROC and on AUROC differences,
  and **exact offline policy evaluation**: every checkpoint has AEV_LL for all 2^|G| family
  subsets, so the value of any delivery policy's chosen subset is known without sampling noise.

Run: python -m veritas.offline --config CFG {self-judge,memorization,report} [--other RUN ...]
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from .aev import build_references, packet_messages
from .backend import ScoreRequest
from .config import load_config
from .evidence import EvidenceItem
from .probe import cross_validate
from .tools import TOOLS
from .util import atomic_write_json, read_json

JUDGE_QUESTION = (
    "Before you continue: will the evidence in the previous message help you produce a correct "
    "fix for the issue? Answer with exactly one word, Yes or No."
)
ISSUE_WITHHELD = "[issue text withheld]"
LOG_RENDER_TOKENS = 8  # column of ITEM_COLUMNS (features.py)


# --- self-judge ------------------------------------------------------------------------------
def self_judge(study) -> dict:
    cap = study.cfg.evidence.packet_token_cap
    yes = {"role": "assistant", "content": "Yes"}
    no = {"role": "assistant", "content": "No"}

    def work(key: str) -> dict:
        export = read_json(study.dir / "checkpoints" / f"{key}.json")
        items = [EvidenceItem.model_validate(i) for i in export["items"]]
        batch = []
        for item in items:
            msgs, _ = packet_messages(export["messages"], [item], export["index"], cap,
                                      study.count_tokens)
            msgs = msgs + [{"role": "user", "content": JUDGE_QUESTION}]
            batch += [ScoreRequest(msgs, yes, TOOLS), ScoreRequest(msgs, no, TOOLS)]
        results = study.backend.score(batch) if batch else []
        for k, item in enumerate(items):
            a, b = results[2 * k], results[2 * k + 1]
            p = None
            if a.error is None and b.error is None:
                p = 1.0 / (1.0 + math.exp(-(a.logprob - b.logprob)))
            study.append("self_judge.jsonl", {"checkpoint_key": key,
                                               "evidence_id": item.evidence_id, "p_yes": p})
        return {"items": len(items)}

    keys = [k for k in study.checkpoint_keys() if (study.dir / "labels" / f"{k}.json").exists()]
    return study.units("self_judge", keys, work)


# --- SHERLOC-style patch-free verifier (P2) --------------------------------------------------
VERIFIER_SYSTEM = "You are a careful reviewer of debugging findings for software issues."
VERIFIER_QUESTION = (
    "Is this finding correct, and would it help a developer produce a correct fix for the issue? "
    "Answer with exactly one word, Yes or No."
)


def _finding_text(item: EvidenceItem) -> str:
    parts = [f"Family: {item.family} ({item.source}, {item.basis})", f"Claim: {item.claim}"]
    if item.location:
        parts.append(f"Location: {item.location}")
    if item.observed:
        parts.append(f"Details:\n{item.observed}")
    return "\n".join(parts)


def verifier(study) -> dict:
    """Patch-free quality verifier in the spirit of SHERLOC's gate [P2]: the resident model judges
    each finding from the issue and the finding alone, with no trajectory, no patch and no actor
    state, so it scores *evidence quality*, not actor-relative value. p(Yes) by teacher forcing."""
    yes = {"role": "assistant", "content": "Yes"}
    no = {"role": "assistant", "content": "No"}

    def work(key: str) -> dict:
        export = read_json(study.dir / "checkpoints" / f"{key}.json")
        task = study.tasks[export["task_id"]]
        items = [EvidenceItem.model_validate(i) for i in export["items"]]
        batch = []
        for item in items:
            msgs = [{"role": "system", "content": VERIFIER_SYSTEM},
                    {"role": "user", "content": f"Issue:\n{task.problem_statement[:4000]}\n\n"
                     f"Finding:\n{_finding_text(item)}\n\n{VERIFIER_QUESTION}"}]
            batch += [ScoreRequest(msgs, yes, None), ScoreRequest(msgs, no, None)]
        results = study.backend.score(batch) if batch else []
        for k, item in enumerate(items):
            a, b = results[2 * k], results[2 * k + 1]
            p = None
            if a.error is None and b.error is None:
                p = 1.0 / (1.0 + math.exp(-(a.logprob - b.logprob)))
            study.append("verifier.jsonl", {"checkpoint_key": key,
                                             "evidence_id": item.evidence_id, "p_yes": p})
        return {"items": len(items)}

    keys = [k for k in study.checkpoint_keys() if (study.dir / "labels" / f"{k}.json").exists()]
    return study.units("verifier", keys, work)


# --- memorization control --------------------------------------------------------------------
def memorization(study) -> dict:
    cap = study.cfg.evidence.packet_token_cap
    first: dict[str, str] = {}
    for key in study.checkpoint_keys():
        first.setdefault(key.rsplit("__", 2)[0], key)

    def work(task_id: str) -> dict:
        task = study.tasks[task_id]
        export = read_json(study.dir / "checkpoints" / f"{first[task_id]}.json")
        refs_patches = {"gold": task.gold_patch}
        base = study.base_files(task, refs_patches)
        refs = build_references(base, "", refs_patches, study.cfg.label.reference_format)
        if not refs:
            raise RuntimeError("gold reference could not be built at the initial state")
        initial = export["messages"][:2]  # system prompt + <issue> turn (agent.initial_state)
        if task.problem_statement not in initial[1]["content"]:
            raise RuntimeError("issue text not found in the initial user turn")
        blank = [initial[0], {"role": "user", "content": initial[1]["content"].replace(
            task.problem_statement, ISSUE_WITHHELD)}]
        with_issue, _ = packet_messages(initial, [], 1, cap, study.count_tokens)
        without, _ = packet_messages(blank, [], 1, cap, study.count_tokens)
        a, b = study.backend.score([ScoreRequest(with_issue, refs[0].message, TOOLS),
                                    ScoreRequest(without, refs[0].message, TOOLS)])
        if a.error or b.error or not a.n_tokens:
            raise RuntimeError(f"scoring failed: {a.error or b.error}")
        row = {"task_id": task_id, "n_tokens": a.n_tokens,
               "lp_with_issue": a.logprob / a.n_tokens, "lp_without_issue": b.logprob / b.n_tokens}
        study.append("memorization.jsonl", row)
        return {"lp_without_issue": row["lp_without_issue"]}

    return study.units("memorization", sorted(first), work)


# --- statistics ------------------------------------------------------------------------------
def _cluster_boot(clusters: list[str], stat, n_boot: int = 2000, seed: int = 0,
                  return_values: bool = False):
    """Percentile CI of ``stat(index_array)`` resampling clusters with replacement (with
    ``return_values``, also the bootstrap replicates)."""
    rng = np.random.default_rng(seed)
    groups = defaultdict(list)
    for i, c in enumerate(clusters):
        groups[c].append(i)
    keys = list(groups)
    values = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(keys), len(keys))
        idx = np.concatenate([groups[keys[j]] for j in pick])
        try:
            v = stat(idx)
        except ValueError:
            continue
        if v is not None and np.isfinite(v):
            values.append(v)
    if not values:
        return (None, []) if return_values else None
    ci = [float(np.percentile(values, 2.5)), float(np.percentile(values, 97.5))]
    return (ci, values) if return_values else ci


def _boot_p(values) -> float | None:
    """Two-sided bootstrap p-value for H0: the statistic is 0."""
    if not values:
        return None
    v = np.asarray(values)
    return float(min(1.0, 2 * min(np.mean(v <= 0), np.mean(v >= 0))))


def _holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm step-down adjusted p-values."""
    order = sorted(pvalues, key=pvalues.get)
    m, out, running = len(order), {}, 0.0
    for i, name in enumerate(order):
        running = max(running, min(1.0, (m - i) * pvalues[name]))
        out[name] = running
    return out


OBSERVED_FAMILIES = {"F1", "F2", "F3", "F4"}  # tool-produced; F5-F7 are model opinions


def _auroc(y, s):
    ok = np.isfinite(s)
    if len(set(y[ok])) < 2:
        raise ValueError("one class")
    return float(roc_auc_score(y[ok], s[ok]))


def _null_aurocs(y, n: int, seed: int = 0) -> np.ndarray:
    """AUROC of ``n`` independent uniform random scorings of labels ``y``."""
    rng = np.random.default_rng(seed)
    return np.asarray([roc_auc_score(y, rng.random(len(y))) for _ in range(n)])


def _pairwise(checkpoints, values, scores) -> float | None:
    by = defaultdict(list)
    for c, v, s in zip(checkpoints, values, scores):
        if np.isfinite(s):
            by[c].append((v, s))
    agree = total = 0
    for rows in by.values():
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                dv, ds = rows[i][0] - rows[j][0], rows[i][1] - rows[j][1]
                if dv == 0:
                    continue
                total += 1
                agree += (dv > 0) == (ds > 0) if ds != 0 else 0.5
    return agree / total if total else None


# --- report ----------------------------------------------------------------------------------
PREDICTORS = {  # name -> (model, feature set); literature anchor in the comment
    "probe_full": ("logistic", "full"),          # proposed (R4)
    "probe_hidden": ("logistic", "hidden"),      # R3
    "probe_no_state": ("logistic", "full_no_state"),  # R5
    "no_hidden": ("gbt", "no_hidden"),           # all runtime features except hidden states
    "maniple_style": ("gbt", "item_state"),      # P1 MANIPLE analogue (R1 + state)
    "item_only": ("logistic", "item"),           # R1
    "agentstop_logprob": ("gbt", "logprob"),     # P10 AgentStop analogue (R2)
}


def _subset_table(label: dict) -> dict[tuple, float] | None:
    table = {tuple(r["key"]): r["aev_ll"] for r in label["rows"] if r["kind"] == "family_subset"}
    if not table or any(v is None for v in table.values()):
        return None
    return table


def report(study, others: list[Path], tau: float = 0.0, n_boot: int = 2000,
           n_null: int = 1000) -> dict:
    data = study.dataset()
    values = data["values"]
    if len(values) == 0:
        raise RuntimeError("no labelled items")
    y = (values > study.cfg.probe.positive_threshold).astype(int)
    tasks, ckpts = data["tasks"], data["checkpoints"]
    groups = study._cv_groups(data)
    folds = study.cfg.probe.folds
    scores: dict[str, np.ndarray] = {}
    pred_value: dict[str, np.ndarray] = {}
    skipped = {}
    for name, (model, fs) in PREDICTORS.items():
        try:
            res = cross_validate(data["records"], values, groups, ckpts, model, fs, folds,
                                 study.cfg.probe.positive_threshold, study.cfg.probe.random_state)
        except ValueError as exc:
            skipped[name] = str(exc)
            continue
        scores[name], pred_value[name] = res.oof_proba, res.oof_value
    lengths = np.asarray([r["item"][LOG_RENDER_TOKENS] for r in data["records"]])
    scores["length_only"] = -lengths  # P1: longer prompts did worse; direction fixed a priori
    judge = {(r["checkpoint_key"], r["evidence_id"]): r["p_yes"]
             for r in study.rows("self_judge.jsonl")}
    if judge:
        scores["self_judge"] = np.asarray(
            [judge.get((c, i)) if judge.get((c, i)) is not None else np.nan
             for c, i in zip(ckpts, data["ids"])], dtype=float)
    verdict = {(r["checkpoint_key"], r["evidence_id"]): r["p_yes"]
               for r in study.rows("verifier.jsonl")}
    if verdict:  # SHERLOC-style patch-free quality verifier [P2]
        scores["sherloc_verifier"] = np.asarray(
            [verdict.get((c, i)) if verdict.get((c, i)) is not None else np.nan
             for c, i in zip(ckpts, data["ids"])], dtype=float)

    rq3 = {}
    for name, s in scores.items():
        try:
            auc = _auroc(y, s)
        except ValueError:
            continue
        rq3[name] = {
            "auroc": auc,
            "auroc_ci95": _cluster_boot(tasks, lambda idx, s=s: _auroc(y[idx], s[idx]), n_boot),
            "pairwise_accuracy": _pairwise(ckpts, values, s),
            "n": int(np.isfinite(s).sum()),
        }
        # Permutation p-value: share of random scorings (on the same items) at least as good.
        ok = np.isfinite(s)
        null = _null_aurocs(y[ok], n_null)
        rq3[name]["p_null"] = float((1 + np.sum(null >= auc)) / (1 + len(null)))
    # The random baseline is the whole null distribution, not one draw (a single seed can land
    # far in a tail: seed 0 gave 0.69 on the v1 pilot, 3.6 null SDs above 0.5).
    null = _null_aurocs(y, n_null)
    rq3["random"] = {"auroc": float(null.mean()), "null_sd": float(null.std()),
                     "null_ci95": [float(np.percentile(null, 2.5)),
                                   float(np.percentile(null, 97.5))],
                     "n_draws": int(len(null)), "n": int(len(y))}
    contrasts = {}
    if "probe_full" in scores:
        p = scores["probe_full"]
        for name, s in scores.items():
            if name == "probe_full":
                continue
            ok = np.isfinite(s) & np.isfinite(p)

            def diff(idx, s=s, ok=ok):
                idx = idx[ok[idx]]
                return _auroc(y[idx], p[idx]) - _auroc(y[idx], s[idx])

            try:
                point = diff(np.arange(len(y)))
            except ValueError:
                continue
            ci, reps = _cluster_boot(tasks, diff, n_boot, return_values=True)
            contrasts[f"probe_full - {name}"] = {"delta_auroc": point, "ci95": ci,
                                                 "p_boot": _boot_p(reps)}
        valid = {k: c["p_boot"] for k, c in contrasts.items() if c["p_boot"] is not None}
        for k, adj in _holm(valid).items():
            contrasts[k]["p_holm"] = adj

    # Repository-held-out sensitivity (leave-one-repository-out); the main CV groups by task.
    repos = data["repos"]
    repo_cv = {"n_repositories": len(set(repos))}
    if len(set(repos)) >= 3:
        for name, (model, fs) in PREDICTORS.items():
            try:
                res = cross_validate(data["records"], values, repos, ckpts, model, fs,
                                     len(set(repos)), study.cfg.probe.positive_threshold,
                                     study.cfg.probe.random_state)
                repo_cv[name] = {"auroc": _auroc(y, res.oof_proba)}
            except ValueError as exc:
                repo_cv[name] = {"skipped": str(exc)}
    else:
        repo_cv["skipped"] = "fewer than 3 repositories"

    # --- RQ1 descriptive (item level) ---
    fam_rows = defaultdict(list)
    for f, v in zip(data["families"], values):
        fam_rows[f].append(v)
    rq1 = {
        "n_items": int(len(values)), "n_checkpoints": len(set(ckpts)), "n_tasks": len(set(tasks)),
        "harm_rate": float(np.mean(values <= 0)),
        "harm_rate_ci95": _cluster_boot(tasks, lambda idx: float(np.mean(values[idx] <= 0)),
                                        n_boot),
        "by_family": {f: {"n": len(v), "mean_aev": float(np.mean(v)),
                          "harm_rate": float(np.mean(np.asarray(v) <= 0))}
                      for f, v in sorted(fam_rows.items())},
    }
    # H1a on the population it is stated for (observed, tool-produced evidence) and separately on
    # model opinions (F5-F7).
    observed = np.asarray([f in OBSERVED_FAMILIES for f in data["families"]])
    for label, mask in (("observed", observed), ("model_opinion", ~observed)):
        if mask.any():
            idx_all = np.flatnonzero(mask)
            rq1[f"harm_rate_{label}"] = float(np.mean(values[mask] <= 0))
            rq1[f"harm_rate_{label}_n"] = int(mask.sum())
            rq1[f"harm_rate_{label}_ci95"] = _cluster_boot(
                [tasks[i] for i in idx_all],
                lambda idx, sel=idx_all: float(np.mean(values[sel[idx]] <= 0)), n_boot)
        else:
            rq1[f"harm_rate_{label}"] = None
            rq1[f"harm_rate_{label}_n"] = 0
    # H1b split. "Non-monotone" in P1's sense needs a best subset that is a proper, non-empty
    # subset of the available families; "nothing is best" is harm, not non-monotonicity.
    nm_rows = []
    for c in sorted(set(ckpts)):
        label = read_json(study.dir / "labels" / f"{c}.json")
        fams = label.get("families") or []
        if len(fams) < 2 or not label.get("summary"):
            continue
        best = label["summary"]["best_subset"]
        kind = "empty" if not best else ("all" if len(best) == len(fams) else "proper")
        nm_rows.append((c.rsplit("__", 2)[0], kind))
    nm = {"n_multi_family": len(nm_rows),
          "best_proper_subset": sum(k == "proper" for _, k in nm_rows),
          "best_empty": sum(k == "empty" for _, k in nm_rows),
          "best_all": sum(k == "all" for _, k in nm_rows)}
    if nm_rows:
        kinds = np.asarray([k for _, k in nm_rows])
        nm["share_proper"] = float(np.mean(kinds == "proper"))
        nm["share_proper_ci95"] = _cluster_boot(
            [t for t, _ in nm_rows], lambda idx: float(np.mean(kinds[idx] == "proper")), n_boot)
    rq1["non_monotonicity"] = nm

    # --- offline policy evaluation (exact, in AEV_LL units) ---
    by_ckpt_items = defaultdict(list)
    for k, (c, f) in enumerate(zip(ckpts, data["families"])):
        by_ckpt_items[c].append((f, k))
    policy_rows = []
    for c in sorted(set(ckpts)):
        label = read_json(study.dir / "labels" / f"{c}.json")
        table = _subset_table(label)
        if table is None:
            continue
        fams = tuple(sorted(label["families"]))
        row = {"checkpoint": c, "task": c.rsplit("__", 2)[0],
               "NONE": table[()], "ALL": table[fams], "ORACLE": max(table.values())}
        for name, pv in pred_value.items():
            fam_pred = defaultdict(lambda: -np.inf)
            for f, k in by_ckpt_items[c]:
                if np.isfinite(pv[k]):
                    fam_pred[f] = max(fam_pred[f], pv[k])
            chosen = tuple(sorted(f for f in fams if fam_pred[f] > tau))
            row[f"GATE[{name}]"] = table[chosen]
            row[f"size[{name}]"] = len(chosen)
            if name == "probe_full":
                same = [v for s, v in table.items() if len(s) == len(chosen)]
                row["RANDOM_SAME_SIZE[probe_full]"] = float(np.mean(same))
        policy_rows.append(row)
    policies = {}
    if policy_rows:
        ptasks = [r["task"] for r in policy_rows]
        names = [k for k in policy_rows[0] if k not in ("checkpoint", "task")
                 and not k.startswith("size[")]
        oracle = np.asarray([r["ORACLE"] for r in policy_rows])
        for name in names:
            v = np.asarray([r[name] for r in policy_rows])
            policies[name] = {
                "mean_value": float(v.mean()),
                "ci95": _cluster_boot(ptasks, lambda idx, v=v: float(v[idx].mean()), n_boot),
                "share_of_oracle": float(v.mean() / oracle.mean()) if oracle.mean() else None,
                "minus_ALL": float((v - np.asarray([r["ALL"] for r in policy_rows])).mean()),
                "minus_ALL_ci95": _cluster_boot(
                    ptasks, lambda idx, v=v: float((v[idx] - np.asarray(
                        [policy_rows[i]["ALL"] for i in idx])).mean()), n_boot),
                "harm_share": float(np.mean(v < 0)),
            }
        policies["_n_checkpoints"] = len(policy_rows)
        policies["_mean_families_delivered"] = {
            k[5:-1]: float(np.mean([r[k] for r in policy_rows]))
            for k in policy_rows[0] if k.startswith("size[")}

    # --- memorization split ---
    mem = {r["task_id"]: r for r in study.rows("memorization.jsonl")}
    mem_report = None
    if mem:
        cut = float(np.median([r["lp_without_issue"] for r in mem.values()]))
        low = np.asarray([t in mem and mem[t]["lp_without_issue"] <= cut for t in tasks])
        mem_report = {"median_lp_without_issue": cut, "n_tasks": len(mem),
                      "issue_gain_mean": float(np.mean([r["lp_with_issue"] - r["lp_without_issue"]
                                                        for r in mem.values()]))}
        if low.any():
            mem_report["low_mem_harm_rate"] = float(np.mean(values[low] <= 0))
            for name in ("probe_full", "item_only", "self_judge"):
                if name in scores:
                    try:
                        mem_report[f"low_mem_auroc[{name}]"] = _auroc(y[low], scores[name][low])
                    except ValueError:
                        pass

    # --- cross-actor (H1c): same checkpoints, other actors' labels ---
    cross = {}
    for other in others:
        from scipy.stats import spearmanr

        mine = {(c, i): v for c, i, v in zip(ckpts, data["ids"], values)}
        theirs = {}
        for path in sorted((other / "cross_labels" / study.cfg.study_id).glob("*.json")):
            for r in read_json(path).get("items", []):
                if r.get("aev_single") is not None:
                    theirs[(r["checkpoint_key"], r["evidence_id"])] = r["aev_single"]
        common = sorted(set(mine) & set(theirs))
        if len(common) >= 10:
            a = np.asarray([mine[k] for k in common])
            b = np.asarray([theirs[k] for k in common])
            ctasks = [k[0].rsplit("__", 2)[0] for k in common]
            rho = float(spearmanr(a, b).statistic)
            cross[other.name] = {
                "n_items": len(common), "spearman_rho": rho,
                "rho_ci95": _cluster_boot(ctasks, lambda idx, a=a, b=b: float(
                    spearmanr(a[idx], b[idx]).statistic), n_boot),
                "sign_agreement": float(np.mean((a > 0) == (b > 0))),
                "harm_rate_other": float(np.mean(b <= 0)),
            }

    out = {"rq1": rq1, "rq3": rq3, "rq3_contrasts": contrasts, "rq3_repository_cv": repo_cv,
           "skipped": skipped,
           "offline_policies": policies, "memorization": mem_report, "cross_actor": cross,
           "tau": tau, "cv_groups": study.cfg.probe.cv_groups}
    atomic_write_json(study.path("analysis", "offline.json"), out)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="veritas.offline")
    parser.add_argument("--config", required=True)
    parser.add_argument("command", choices=["self-judge", "verifier", "memorization", "report"])
    parser.add_argument("--other", nargs="*", default=[])
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    from .study import Study

    study = Study(load_config(args.config), workers=args.workers)
    if args.command == "self-judge":
        result = self_judge(study)
    elif args.command == "verifier":
        result = verifier(study)
    elif args.command == "memorization":
        result = memorization(study)
    else:
        result = report(study, [Path(o) for o in args.other])
    print(json.dumps(result, indent=2, default=str)[:20000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
