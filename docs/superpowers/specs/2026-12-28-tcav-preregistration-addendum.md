# TCAV preregistration addendum (Stages 0, 1 and 2)

Date: 2026-12-28. Design: `2026-12-08-tcav-design.md` (cited as "spec"). Status: **DRAFT, to be
reviewed by the author, then committed before the first TCAV `sample` phase on the GPU host.**
Once committed, this file is not edited; any later change is a new dated addendum, and analyses
not fixed here are labelled post hoc in the paper.

## 0. Why one addendum

The spec asks for one addendum before Stage 0b and one before Stage 1. The target is now ICML 2027
(abstract 14 January 2027, full paper 22 January 2027, AoE), so both are fixed here, **before any
TCAV data exists** (including the Stage 0a base rate). This is stricter than the spec: no number
below can depend on a TCAV result. The only rule that the spec let Stage 0a inform, the ceiling
rule, is fixed at the spec's value (p_NONE > 0.8).

## 1. Units, conditions, outcome (unchanged from spec 6)

- Unit: one evidence item at one frozen checkpoint export. Conditions NONE, REAL, TWIN, PARA;
  ladder L3, L2, L1 per checkpoint (spec 6.1). Decoding, renderer, packet cap and chat template
  from the agent's v4-style study config. Common random numbers across conditions.
- N = 16 samples per unit and condition (`sampling.n_samples`).
- A sample ends at the first acting tool call; at most 3 turns and 1,536 new tokens; a sample
  without an acting call is "no action" and counts as not goal-directed (spec 6.3).
- **Primary outcome:** goal-directed = the action's target intersects the gold-patch files (view,
  open, path-scoped search, edit, or a test run whose test covers a gold function).
- Parse failures and "no action" shares are reported per condition, never dropped.

## 2. Exclusions (fixed)

| Rule | Applies to | Reported as |
|---|---|---|
| Twin cannot be built or verified (spec 6.2 table) | the item | count and reason per family |
| Ladder card cannot be built | the checkpoint's ladder | count and reason |
| p_NONE > 0.8 at the checkpoint (ceiling) | the checkpoint, for T1 and T2/T3 | count |
| Checkpoint cannot be restored to its exact tree hash | the checkpoint | count |
| Prompt + packet + 1,536 tokens over the context limit | the unit | count ("context_exceeded", scored as no action) |
| Unknown grade (T5, T7, k-step) | the rollout | count; never a pass or a fail |

No other exclusion is allowed. Excluded units are not replaced.

## 3. Decision rules

All CIs are 95% task-clustered percentile bootstrap CIs with 5,000 draws, seed 0
(`analysis.n_boot`, `analysis.seed`).

| ID | Estimand and population | Decision |
|---|---|---|
| T1 (Stage 0 gate) | ladder means and L3 − L1 per checkpoint, non-ceiling checkpoints | Supported if L3 ≥ L2 ≥ L1 in means and the L3 − L1 CI is above 0 |
| T2 | information effect (REAL − TWIN), items of F1–F4 pooled, on-target stratum | CI above 0 → supported; CI inside (−δ, +δ) → equivalent to zero; otherwise inconclusive |
| T3 | presence − information, items of F5–F6 pooled, on-target stratum | Supported if the CI excludes 0 and the mean is positive |
| T4 | ρ(AEV_LL, presence) − ρ(AEV_LL, information), Spearman, items with an AEV_LL singleton label, both strata | Supported if the CI of the difference (bootstrap recomputes both ρ per draw) is above 0 |
| T5 (secondary) | ρ(information, Δ) − ρ(AEV_LL, Δ) for Δ ∈ {Δresolved, ΔF2P} on the v4 branches, same surviving units | Supported if the CI is above 0; reported with the outcome's seed-to-seed split-half reliability as its ceiling. Expected underpowered |
| T6 | T2's estimate per run: A1 on Lite, Qwen3-Coder-30B-A3B on Lite, Devstral-Small on Lite, A1 on SWE-rebench-V2 | Holds if the point estimate is positive in every run that was completed; Cochran's Q and I² are descriptive |
| T7 | resolve rate, TCAV selector vs ALL, NONE, RANDOM_SAME_SIZE, GATE (GATE for A1 only), paired (task, seed) blocks on held-out dev tasks, seeds 30 and 31 | Supported against a baseline if the paired difference CI is above 0 and the exact McNemar p, Holm-adjusted across that agent's baselines, is below 0.05, and TCAV's mean tokens are not above the baseline's |

- **δ = 0.05** on the goal-directed rate (`analysis.delta`); it is also the smallest effect size
  of interest for T2 and T3.
- **Strata** (as `twins.stratum` and `observed.build_observed_twin` compute them): a real item is
  **on_target** if it names a gold-patch file or a gold function (for F1–F4 also if one of its
  tests is a FAIL_TO_PASS test); **covered_only** if it names only files executed by the
  FAIL_TO_PASS tests; **off_target** otherwise. T2 and T3 use on_target. covered_only is reported
  separately (exploratory). off_target is a null check: its information effect is expected to be
  inside (−δ, +δ).
- **Stage 0 gate:** T1 supported, split-half reliability of L3 − L1 reported, and twin yield of
  at least 50% for F1 or F2 (`stage0_observed_yield.yaml`). If T1 fails, Stage 1 does not start
  with the next-action outcome; the pilot is repeated with the k = 10 outcome as primary (spec 6.4)
  and the next-action result is reported as a failed instrument check.
- **Selector acceptance (before T7):** with repository-grouped cross-fitting (`selector.folds`),
  the out-of-fold prediction for each real item minus that for its twin has a task-clustered CI
  above 0, and the share of items with real ranked above twin has a CI above 0.5
  (`acceptance.passed`). If it fails, T7 is not run for
  that agent and the failure is reported.

## 4. Robustness model (deviation from spec 6.5, fixed before data)

The spec names a mixed-effects logistic model. It needs a dependency the spec forbids adding
(`pyproject.toml` is not edited). It is replaced, before any data, by a **Mantel–Haenszel common
odds ratio stratified by unit** (each item at its checkpoint), with a task-clustered bootstrap
CI, for REAL vs TWIN (T2 population) and TWIN vs NONE (T3 population). A result is "stable to
the robustness check" if the odds ratio lies on the same side of 1 as the risk difference and its
CI excludes 1. Stratifying by unit absorbs item and task intercepts, the role of the random
effects in the spec's model.

## 5. Scope for ICML 2027 and the order of cuts (fixed)

Runs, in this order of priority. If time runs out, runs are cut from the bottom, and every cut
run is named in the paper as not run:

1. A1 on Lite: Stage 0 (T1 gate), Stage 1 (T2–T4, k-step), criterion (T5).
2. A1 selector and T7 rollouts on Lite.
3. Qwen3-Coder-30B-A3B on Lite: format gate, collection, Stage 1 (T6, and T4 if labels exist).
4. A1 on SWE-rebench-V2: harness check, collection, Stage 1 (T6, post-cutoff benchmark).
5. Devstral-Small on Lite: format gate, collection, Stage 1 (T6).
6. T7 for Qwen3-Coder and Devstral.

The k-step subset is 10 units per (family, stratum), k = 10 steps, 2 samples per condition
(`kstep` in the configs). Selector settings as in `configs/tcav/stage1_a1_lite.yaml`.

## 6. Exploratory (labelled as such)

Per-family (not pooled) effects; action-type distributions; edit overlap with gold hunks; the
correlation of the next-action information effect with the k-step effect; AEV_LL correlations in
Stage 0; any analysis by checkpoint position or task difficulty.
