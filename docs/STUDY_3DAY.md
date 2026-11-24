# VERITAS 3-day study on SWE-bench Lite: protocol as run, deviations, threats

This file records what was actually run for the 3-day study, every deviation from
[ARCHITECTURE.md](ARCHITECTURE.md), every bug fixed during the run, and every host interruption,
each with its effect on the results. Numbers in the paper come only from the run directory
(`runs/actor1-lite3d-nf4xml-v2`) through `veritas analyze`, `python -m veritas.offline report`
and `python -m veritas.paper`.

## 1. Runs

| Run | Role | Config | Status |
|---|---|---|---|
| `actor1-lite3d-nf4xml-v1` | Pilot (kept, not reported as a result) | `configs/swe_bench_lite_3day.yaml` | 159 rollouts; 105/174 labelled checkpoints had no evidence (see §3, D7) |
| `actor1-lite3d-nf4xml-v2` | **Main study** | `configs/swe_bench_lite_3day_v2.yaml` | identical to v1 except `evidence.producer_prefix: "{"` |
| `actor2-qwen25coder14b-lite3d-v1` | Second actor, re-scores v2 checkpoints (H1c) | `configs/swe_bench_lite_3day_actor2.yaml` | cross-label only |

Fixed for every phase of a run: weights (pinned revisions in the configs), precision (bitsandbytes
NF4), chat template, prompts, producers, token caps and cost model. A config change creates a new
`study_id`; the ledger refuses to mix configurations (`config.json` digest).

## 2. Pipeline (one writer per run; resumable; power-loss safe)

`veritas-ops/pipeline3d.sh` (main) and `veritas-ops/pipeline_topup.sh` (extension), restarted by
`veritas-ops/resume.sh` after any interruption:

prepare → gold validation → split → collect (rollouts; checkpoint snapshots) → label (exhaustive
2^|G| family-subset AEV_LL + item singles + BSG bug-discrimination replay) → self-judge (R9) →
memorization control → SHERLOC-style verifier (P2) → train (probes, task-grouped CV) → offline
report [Result 1] → actor 2 cross-label → report with H1c [Result 2] → validation rollouts
(AEV_RO; arms NONE/TOP/BOTTOM/ALL) → final report and `analyze` [Result 3] → paper bundle.

Durability: every result file is written atomically with fsync before its `unit_done` ledger
record; a torn final JSONL line (power cut mid-append) is moved aside by `resume.sh` and that unit
re-runs; the hash chain is verified before any phase starts.

## 3. Deviations from ARCHITECTURE.md

| # | Architecture | As run | Why | Effect / how reported |
|---|---|---|---|---|
| D1 | SWE-rebench-V2 post-cutoff tasks (primary) | SWE-bench Lite (2023, pre-cutoff) | 3-day budget, images available locally | Contamination risk for AEV_LL. Memorization control: log p(gold edit ∣ issue withheld) per task; RQ1/RQ3 re-reported on the low-memorization half. Stated as the main threat. |
| D2 | All gold-valid tasks | 245/300 gold-valid; main run collected 125 tasks (one seed) before the deadline-driven cut | 47 images could not be pulled (Docker Hub TLS `bad record MAC` on this link); 6 psf/requests tasks need internet (sandbox is `--network none` by design, to stop fix lookup); 2 matplotlib tasks have environment-dependent tests | Per-repository counts reported. Top-up pipeline extends the same run to all gold-valid tasks (same config) when images arrive. |
| D3 | bf16/FP8, 24 GB GPU | NF4 4-bit on a 16 GB RTX 5080 | int8 ran at 6 tok/s; FP8 needs a C compiler not installed; bf16 does not fit | Same precision in every phase (labels, hidden states, rollouts). |
| D4 | Agent harness as trained (OpenHands) | Own harness; SWE-Lego template with XML tool calls + lenient parser | JSON tool calls broke on unescaped quotes | Rollouts ending on 3 consecutive unparsable replies are reported (`format_errors`, ≈17–22%). Checkpoints before that point are valid states. |
| D5 | ZPD screen (pass@4 in [0.1, 0.9]) | No screen; one collection seed | Budget | Resolve rate ≈ 10%; labels use the gold-patch reference, which does not need actor success. |
| D6 | F1–F7 | F1–F6 (64 family subsets) | Budget (128 → 64 subsets) | — |
| D7 | Producers as specified | v2 prefills model-opinion producer replies with `{` | SWE-Lego ignored "reply with one JSON object" and wrote prose to the token cap: F5 almost never parsed in v1 | v1 kept as pilot; v2 is the main study. Checkpoints with ≥2 families rose from 20 to ≈130. |
| D8 | Repository-grouped CV | Task-grouped CV (primary) + leave-one-repository-out (sensitivity) | Lite has 10 usable repositories; django dominates | Both reported (`rq3_repository_cv`). |
| D9 | Actor 2: Qwen3-Coder-30B-A3B | Qwen2.5-Coder-14B-Instruct (NF4), cross-label only | 30.5 B parameters at NF4 ≈ 17 GB > 16 GB; CPU offload makes exhaustive scoring take days | H1c compares two different families and sizes on identical checkpoints. |
| D10 | RQ4 confirmation rollouts | Exact offline policy evaluation in AEV_LL units | Budget | Reported as an estimation result, not a resolved-per-credit test. |
| D11 | RQ2 as specified | 30 checkpoints × 4 arms × 2 seeds, 4 workers; **secondary outcome (FAIL_TO_PASS pass fraction) declared on 2026-11-24, before any main-study validation branch ran** | Binary resolution at ≈10% base rate gives mostly-zero deltas | Primary H2 stays ΔResolved; secondary reported with its own CI. Wall-clock caps reported per arm. |
| D12 | H1b index (§4.3c): best subset is a strict subset | Reported as written **and** a stricter P1-faithful share (≥2 families, best = proper non-empty subset); verdict uses the stricter one | "Nothing is best" is harm, not non-monotonicity | Both in `tables.md` (tab:h1b). |

## 4. Bugs found and fixed during the run (none altered collected data)

| Date | Bug | Found by | Fix | Data affected? |
|---|---|---|---|---|
| 11-22 | JSON tool calls with unescaped quotes | rollouts | XML template + lenient parser (tests) | No (v1 restarted) |
| 11-23 | Random baseline was one draw (AUROC 0.69, top 0.1% of null) | report review | null distribution over 1000 draws; permutation p for every predictor | Analysis only |
| 11-23 | Adding a config field changed digests of existing runs | pipeline abort | digest omits new fields at their default | No |
| 11-24 | Branch restore: first `git add -A` in a cold container killed at 120 s with no message | smoke test on real data | git limit 900 s; errors name exit code/timeout. Restore-time git is not charged to the branch budget | No (validation had not started) |
| 11-24 | H1c analysis read cross-labels from the wrong direction (n = 0) | smoke test | both layouts; test with a known answer (negated scorer ⇒ ρ = −1) | Analysis only |
| 11-24 | H1b share averaged over single-family checkpoints | review | see D12 | Analysis only |
| 11-24 | Actor-2 weights never finished downloading (stalled 11-22) | pre-flight check | resumed with sha256 verification of every shard | No (cross-label had not run) |
| 11-24 | Feature `.npz` not written atomically | durability review | atomic write + fsync | No |

## 5. Host interruptions

| When | What | Effect |
|---|---|---|
| 11-22 | Drive C full (image pulls) | WSL distro moved to D (HDD); no data lost |
| 11-23 12:29 → 11-24 11:50 | PC put to sleep from the user session | ≈23 h lost; ledger and all files verified intact; collection stopped at 125 tasks |
| 11-24 12:31 | Unclean reboot (Kernel-Power 41, no bugcheck/WHEA: power loss or hard reset) | Ledgers verified; pipeline resumed at labelling |

## 6. Threats to validity (paper)

- **Contamination (D1).** SWE-Lego and Qwen2.5-Coder may have seen Lite fixes. Mitigation:
  memorization split; AEV is a *difference* of log-likelihoods under the same reference, so a
  memorized reference shifts both terms. Not eliminated.
- **Single benchmark, single primary actor, one seed per task.** Claims are about this actor on
  Lite; H1c tests actor dependence with one second actor.
- **Estimator validity (RQ2) is small-sample.** 30 checkpoints; intervals reported, not tests.
- **Harness differences (D4).** Absolute resolve rates are not comparable to leaderboard numbers.
- **Quantization (D3).** All phases share NF4; conclusions are about the NF4 actor.

## 7. Pilot vs. main study (replication check)

The v1 pilot (130 items) suggested RQ3 effects (probe AUROC 0.64; GBT without hidden states 0.70).
With the v2 main study (364 items, 155 checkpoints, 93 tasks) these shrank to chance (probe 0.553,
CI [0.473, 0.640]; GBT without hidden states 0.470): regression to the mean on a small pilot. RQ1
effects replicated (pilot harm 61%, main 57%; H1b supported in both). Per ARCHITECTURE.md, RQ3 is
reported as a negative result; no predictor was added after seeing v2 Result 1, and any later
predictor is labelled exploratory.

## 8. Validation-load note (RQ2)

The cost budget counts sandbox seconds, and validation runs with 4 workers on the same host, so a
branch may reach `credit_cap` at a different step than the original rollout would have. All arms of
a checkpoint run under the same conditions, so the paired NONE/TOP/BOTTOM/ALL contrasts are
unaffected; terminations are reported per arm.

## 9. Sample extension (top-up) and optional stopping

Extending v2 to every gold-valid task was decided on 2026-11-23 (user request at ~12:00;
`pipeline_topup.sh` written 12:17), **before** v2 Result 1 existed (2026-11-24 13:30). The
extension uses the same config and study_id and runs only after the main pipeline has finished.
The paper reports both the main-pipeline results (frozen in `analysis/` at PIPELINE DONE; copy kept
as `analysis_main/`) and the extended results, so the extension cannot be read as stopping when a
test turned significant.

## 10. Bug-discrimination x value (RQ1 2x2)

Among observed-test items with a BSG label (n = 33), 0 of 14 bug-discriminative items had AEV > 0,
vs. 6 of 19 non-discriminative items (Haldane OR 0.07; Fisher exact p = 0.027, two-sided). Small n:
reported as a secondary RQ1 result.

## 11. RQ2 result (estimator validity), 2026-11-24 23:40

240/240 validation branches graded (30 checkpoints x 4 arms x 2 seeds; 0 grading errors).
Resolved per arm: TOP 10/60 (16.7%), NONE 7/60, BOTTOM 7/60, ALL 6/60 (10.0%).

- H2 (primary): Spearman(AEV_LL, dResolved vs NONE) = -0.027, task-clustered 95% CI [-0.171, 0.144],
  90 pairs. 87% of rollout deltas are exactly zero. The CI excludes the pre-registered threshold
  rho >= 0.3: **H2 not supported**.
- Secondary (dFAIL_TO_PASS fraction, declared before validation): rho = -0.090 [-0.275, 0.110].
- TOP vs BOTTOM: +5.0 points (16.7% vs 11.7%), CI [-2.0, 15.2], McNemar p = 0.45 (5 vs 2 discordant).
- Terminations: credit_cap 30-39 and max_steps 14-20 per arm dominate; format_errors 5-9.

Consequence: RQ1 effects are statements about the actor's likelihood of the reference fix, not
about task resolution. The paper states this; the validation is underpowered for small effects
(rare resolution), so "no detectable agreement", not "proven disagreement", except that rho >= 0.3
is excluded.

## 12. H1c result and main-pipeline end, 2026-11-25 00:31

Actor 2 (Qwen2.5-Coder-14B, NF4) re-scored the same v2 evidence items: Spearman of item AEV
between actors = -0.124, 95% CI [-0.250, 0.013], 354 pairs. H1c (rho < 0.6) supported: evidence
value is actor-specific. Caveat for interpretation: with H2 not supported, near-zero cross-actor
agreement is also consistent with AEV_LL being dominated by actor-specific likelihood effects
rather than task-level evidence quality; the paper states both readings.
PIPELINE DONE 00:31:48; main results frozen in `analysis_main/`. Top-up started 00:32:57 (it had
exited on 11-24 13:32 because it acquired the lock during the post-reboot gap before the main
pipeline resumed; restarted by hand after PIPELINE DONE).
