# VERITAS preregistration addendum: post hoc controls, specified before computation

**Date:** 5 December 2026 (committed before any of the analyses below was computed; the commit
time on the public repository is the timestamp).
**Applies to:** the finished v4 study (`configs/swe_bench_lite_v4.yaml`, run
`runs/actor1-lite-v4`), whose preregistered hypotheses H1a–H3 (fixed 2026-11-20) and verdicts are
**unchanged** and will be reported exactly as computed.
**Source:** `reports/VERITAS v4 fix plan for A-star submission.md` §5 (C1–C9) and §13 (N1–N6).

Everything below is **post hoc**: it was designed after the v4 results were known, in response
to an external review. It is labelled "post hoc, specified before computation" in the paper. No
tasks, rollouts, labels, branches, predictors or thresholds of the original study change. The new
measurements are additional forward passes and 120 additional branches on the existing frozen
checkpoints.

## 0. What had been computed before this addendum

- All v4 results in `runs/actor1-lite-v4/analysis/{report,extended,offline}.json`.
- **N4a (RQ2 contrast audit)**, planned as the first step because it is descriptive and decides
  only how RQ2 is worded. Result: 30 validated checkpoints; 25 carry exactly 2 items, 2 carry 3,
  1 carries 5, 2 carry 6; TOP and BOTTOM are {F5, F6} at 26 of 30 (86.7%); the TOP − BOTTOM gap
  in $\mathrm{AEV}_{LL}$ ranges 0.004–0.116 (median ≈ 0.03) and exceeds √2·τ* = 0.206 at **0 of
  30** checkpoints (it exceeds τ* = 0.145 at 0 of 30). RQ2 will say that TOP and BOTTOM were
  items the label itself cannot tell apart.
- A dry run of the N2 card builder (which cards can be built, and how each L1 file is chosen; no
  scores; `scripts/ladder_dryrun.py`, output `runs/actor1-lite-v4-scorer/ladder_dryrun.json`).
  Result: cards for all 570 checkpoints, no errors; L1 file from the agent's own opened files at
  405 checkpoints and from the gold file's directory at 165; gold symbol found at 494 (the other
  76 change module-level code, so L3 names file and lines only); an L0 donor exists at all 570.

## 1. Common conventions

- **Population:** items of the train/dev split with a finite single-item value
  (1,274 items, 570 checkpoints), as in the original analyses.
- **Intervals:** 95% percentile intervals from 2,000 bootstrap resamples of whole **tasks**
  (seed 0), unless a quantity was preregistered with repository clusters, in which case both are
  reported.
- **Scale:** variance components are computed on **rank-based inverse-normal (RIN) scores**
  (Φ⁻¹((rank − 0.5)/n), per measurement, on the common item set), with raw values as a
  robustness row.
- τ* = 0.1454 (1.96 × the format-variant noise SD, as published).
- Analyses are run by `python -m veritas.extended` and exported as `\vNew...` macros by
  `python -m veritas.macros`. Each new function has a unit test with a known answer.

## 2. New measurements

### N1 — placebo × format generalizability study (actor 1; forward passes)

New variants of `veritas variant` (`src/veritas/variants.py`):
- `placebo_crosstask_format`: the existing `placebo_crosstask` donor rendered in the `format`
  variant's alternative template (P_B);
- `placebo_crosstask_2`: a second, independent cross-task donor (same rule, salt
  `placebo-draw-2`, the first donor excluded), original format (P′_A).

With X_A the real item (original format), X_B its `format` reading, para_A its `paraphrase`
reading and P_A the existing cross-task placebo, on the items that have all six readings:

| Component | Estimator (share of Var(X_A)) |
|---|---|
| Receptiveness R | Cov(X_A, P_A) |
| Receptiveness surviving a format change R′ | Cov(X_A, P_B) |
| Format-invariant content S | Cov(X_A, X_B) − Cov(X_A, P_B) |
| Card-specific (content × format) F | Cov(X_A, para_A) − Cov(X_A, P_A) − S |
| Noise e | Var(X_A) − Cov(X_A, para_A) |
| Placebo reliability r_P | Corr(P_A, P′_A) |

Also reported: the reliability of the placebo-adjusted value D = X − P,
r_D = (½(r_X + r_P) − ρ_XP)/(1 − ρ_XP), with r_X = paraphrase and = format reliability. Each
component separately for observed (F1–F4) and model-written (F5, F6) items.

**Readings (fixed now):**
- (a) CI of S includes 0 and its upper bound is < 0.10 → "the label carries no format-invariant
  content; what looks like content is the rendering of the card".
- (b) CI of S includes 0 and its upper bound is ≥ 0.10 → "format-invariant content is not
  distinguishable from zero, but a share up to the upper bound cannot be excluded".
- (c) CI of S excludes 0 and S < R → "checkpoint-dominated with a small but real content signal".
- (d) CI of S excludes 0 and S ≥ R → drop "mostly not a property of the item"; the paper is then
  about format sensitivity and actor specificity.

C1 (the plan's original decomposition, which confounds S with F) is reported as well, labelled as
superseded by N1.

### N2 — gold-location ladder, known-groups validity (actors 1 and 3; forward passes)

New variant `ladder` (`src/veritas/ladder.py`). Cards are rendered exactly like F5 localization
findings (same renderer, header, family, `model opinion` basis, severity) and carry the same claim
at every level: "The code that has to change to resolve the issue is most likely at the location
below." Only the location changes:
- **L3** `path::symbol (lines a-b)`: first non-test file of the gold patch; symbol from git's hunk
  header if it names a `def`/`class`, else the nearest `def`/`class` above the first changed base
  line (omitted at module level); a–b the changed base lines of the first hunk;
- **L2** the gold file path only;
- **L1** the last file the agent opened with its editor that exists at the base commit
  (`git ls-files`), is a `.py` file, is not a test and is not touched by the gold patch; if there is
  none, a sibling source file (same directory, then same top-level package, then repository;
  deterministic hash order, `__init__.py` last);
- **L0** the existing cross-task placebo of the checkpoint's first F5 item (or, without an F5 item,
  a same-rule donor for a synthetic F5 key).
The checkpoint's real F5 items are re-scored in the same pass. Each card is scored singly against
the neutral packet, with the max-reference value of Eq. (1) (**primary**) and the gold-reference
value (secondary). Actor 3 scores the identical cards (`--cards`). Cards are calibration
instruments only and are never used as evidence in any other analysis.

**Tests:**
- **K1:** L3 − L0, paired by checkpoint: mean with task-clustered CI, also in units of τ*.
- **K2:** monotone ordering L3 ≥ L2 ≥ L1: the mean within-checkpoint slope of value on level
  (1, 2, 3) with a task-clustered CI, plus the two adjacent contrasts. K2 holds if the slope's CI is
  above 0 and neither adjacent contrast's CI lies entirely below 0.
- **K3:** (mean real F5 − mean L0)/(mean L3 − mean L0) over checkpoints with a real F5 item, with
  a task-clustered CI: how much of the attainable content signal real localizations carry.

**Readings:**
- K1's CI excludes 0 with mean L3 − L0 ≥ τ*, and K2 holds → "the label is content-sensitive";
  K3 then says how content-poor real evidence is ("the label detects reference-aligned content
  when it is there; harness evidence carries little of it").
- K1's CI excludes 0 but the mean is < τ* → "content-sensitive, but the attainable content signal
  is smaller than the label's noise floor".
- K1's CI includes 0 → "content-blind at checkpoints".
Title rule: keep *Placebo Evidence Scores Just as Well…* if K1's CI includes 0; otherwise change
it to *What Gold-Likelihood Context Utility Measures at Coding-Agent Checkpoints*.

### N3 — instrument-sensitivity arms (120 branches)

`veritas validate-controls`: at the same 30 validated checkpoints, arm **GOLD_HINT** delivers the
L3 card and arm **WRONG_HINT** the L1 card (the identical card N2 scored), with the same two seeds
(1000, 1001) and the same budgets as the original arms. Rows go to `validate_controls.jsonl`; the
existing NONE arm is the baseline.

**Tests:** ΔResolved and ΔF2P of each arm vs NONE, paired by checkpoint × seed: mean difference with
a task-clustered CI and an exact McNemar test on resolved.
**Readings:**
- GOLD_HINT − NONE resolved: CI above 0 and McNemar p < 0.05 → "the instrument detects a strong
  evidence effect at these checkpoints; the RQ2 null for real items is informative".
- Otherwise → "at these checkpoints the outcome is insensitive even to the strongest available
  evidence; the RQ2 null is uninformative about criterion validity", and RQ2 is described that way.
- WRONG_HINT − NONE with a CI below 0 → "the instrument also detects harm".
- Dose–response (exploratory): Spearman of AEV_LL with ΔResolved and ΔF2P over the original
  TOP/BOTTOM/ALL points plus the L3 and L1 points.

## 3. Analyses of existing and new artefacts

- **C2 (H1b against a noise null).** σ_set = SD(order − original)/√2 over non-empty family
  subsets. Exchangeable null: per checkpoint with ≥ 2 families, every non-empty subset value is the
  checkpoint's mean non-empty value plus N(0, σ_set²), the empty set stays 0; the share whose best
  subset is a proper non-empty subset, 2,000 replicates (seed 0). Noise-aware share: best proper
  subset beats the full set by > 1.96·√2·σ_set. **H1b holds beyond noise** only if the observed
  share exceeds the null's 97.5th percentile, or the noise-aware share's CI lies above 0.
- **C3 (gold-only harm; own-rollout split).** Harm under the gold reference only: logp_gold(item) −
  logp_gold(neutral) ≤ 0, for v4 and the pilot. v4 items split by whether the checkpoint's own
  rollout resolved.
- **C4 (outcome reliability, attenuation ceiling).** ΔResolved and ΔF2P (arm − NONE) from seed
  1000 and from seed 1001 separately, correlated (Pearson) across the TOP/BOTTOM/ALL × checkpoint
  pairs; Spearman–Brown r_y = 2r/(1 + r) (0 if r ≤ 0). Ceiling = √(r_x r_y) with r_x = paraphrase
  reliability (primary) and format reliability; disattenuated ρ = 0.084/ceiling. If the ceiling is
  ≤ 0.35, RQ2 is written as "rules out a strong link, not a weak one".
- **C5.** A1–A2, A1–A3, A2–A3 agreement on the items all three scored; A1–A3 disattenuated.
- **C6.** Harm, cross-task placebo content effect, format reliability and A1–A3 agreement for
  observed (F1–F4) vs model-written (F5, F6) items.
- **C7 (exploratory).** R_c = mean placebo value (cross-task and length) at each validated
  checkpoint; Spearman with ΔResolved(ALL − NONE) and ΔF2P(ALL − NONE).
- **C8.** Share of the 570 checkpoints whose diff touches a gold file; harm rate and placebo ρ by
  stage.
- **C9.** Task-clustered CIs of the harm rate next to the repository-clustered ones.
- **N4b (component criterion test; estimates only).** For each TOP/BOTTOM branch point:
  R̂_c = mean cross-task placebo value at its checkpoint, PA = X − P_item. Standardized OLS of ΔF2P
  and of ΔResolved on (R̂_c, PA), checkpoint-clustered bootstrap CIs. Never reported as "PA works".
- **N4c (transfer).** Spearman of actor 3's value of the delivered item (full set for ALL) with
  actor 1's ΔResolved and ΔF2P.
- **N5 (gap budget).** Starting at ρ = 1: × √r_y (C4) × √share_S (N1; S on the RIN scale, floored
  at 0) [× the A1–A3 agreement for a label scored by another model], against the observed 0.084.
- **N6 (validity card).** One function summarising the agreements, components, K1–K3 and the
  ceiling for actors 1, 2 and 3 (where the readings exist).
- **G2/G3 (optional GPU additions):** the pilot's checkpoints re-scored with the v4 FP8 vLLM scorer
  (same template as the pilot), and a paraphrase variant for actor 3. Actor 3 scores **actor 1's
  paraphrase texts** (the cached rewrites are copied, not regenerated), so the two actors' paraphrase
  reliabilities refer to identical texts, as the ladder cards do.

## 4. What will not change

Preregistered verdicts (H1a not supported, H1b supported as operationalized, H1c supported, H2 not
supported, H3 not supported), deviations D1–D16, the bug table, the pilot table, the memorization
split and the exploratory Holm family are reported unchanged. Any deviation from this addendum is
logged in `docs/STUDY_3DAY.md` with its reason.
