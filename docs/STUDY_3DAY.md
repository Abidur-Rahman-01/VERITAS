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
| D13 | Agent harness as trained (OpenHands) | **v4 (reported study):** OpenHands-0.53 CodeAct format reproduced (system prompt, `swe_default.j2`, bare `<function=...>` calls, observations as user turns, `think` tool), 100 steps, 2,048 tokens per reply, 49,152-token context with observation masking at 36,864 (keep last 10), incremental cost accounting. Supersedes D4 for v4 | v3 diagnostics: 8.5% resolved, 55% of rollouts ended on the cost cap, 23% on format errors; v1-v3 ran the actor off its training distribution (section 16) | Decided 2026-11-28 by the user after the v2/v3 results were known; justified by harness diagnostics only. v1-v3 kept and reported as pilots. v4: 36.1% resolved, no format-error or cost-cap endings. |
| D14 | One precision in every phase | **v4:** rollouts and AEV scoring on vLLM 0.32 with FP8 weights and FP8 KV cache; hidden-state features (RQ3 inputs only) on the HF server in NF4. Supersedes D3 for v4 | 100-turn rollouts with HF `generate` would need about 60 GPU-hours for collection; vLLM has no NF4 and exposes no hidden states | The actor that acts is the actor that values evidence. RQ3 features come from the same weights at a different precision. Actor 3 on the same vLLM settings; actor 2 stays NF4 on HF with a 24,576-token context (longer checkpoints not scored). |
| D15 | Every labelled unit completes | **v4:** 3 of 573 label units failed on 2026-11-29 (one dropped vLLM connection; two binary, non-UTF-8 resolved-rollout references) and were **retried on 2026-12-02** after the `refset` fix: 573/573 labelled | `veritas label` exits 0 when units fail, so the pipeline had continued | The retry used the same config, weights and server; the two sphinx checkpoints are labelled against the gold reference only (the binary rollout reference is not applicable). Self-judge and verifier were run for the same 3 checkpoints (3/3 each). The RQ2 validation plan (drawn on 2026-11-29 from 570 labels) is unchanged. |
| D16 | RQ2 with 4 workers | **v4:** 3 workers, 30 checkpoints x 4 arms x 2 seeds | Same worker count as v4 collection (`COLLECT_WORKERS=3` in `pipeline_v4.sh`) | No branch ended on the cost cap (incremental accounting), so the no-cost-cap sensitivity analysis equals the primary analysis. |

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
| 11-25 | Probe PCA ran on all columns, so ~20 item/state/log-prob features were swamped by ~12k hidden dimensions (`full` = `hidden` to 3 decimals) | results audit | PCA on the hidden block only; dense columns pass through (`probe._reducer`) | Analysis only; main-pipeline numbers kept in `analysis_main/`, fixed numbers from the top-up `train` onward. Learning curve at the full main sample gives the same AUROC (0.554), so no conclusion changes |
| 11-25 | ECE reported 0.000 for every model: isotonic calibration fitted and evaluated on the same out-of-fold scores | results audit | cross-fitted (task-grouped) isotonic calibration; uncalibrated ECE also reported | Analysis only (calibration is not used by any hypothesis test) |

## 5. Host interruptions

| When | What | Effect |
|---|---|---|
| 11-22 | Drive C full (image pulls) | WSL distro moved to D (HDD); no data lost |
| 11-23 12:29 → 11-24 11:50 | PC put to sleep from the user session | ≈23 h lost; ledger and all files verified intact; collection stopped at 125 tasks |
| 11-24 12:31 | Unclean reboot (Kernel-Power 41, no bugcheck/WHEA: power loss or hard reset) | Ledgers verified; pipeline resumed at labelling |
| 11-25 01:52 | Unclean reboot (Kernel-Power 41, EventLog 6008), third hard reset in two days | Top-up collection stopped at 140/291 tasks; ledgers verified, torn tails repaired; resumed 02:20 (`resume.sh`) |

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

## 13. Measurement-validity extension (decided 2026-11-25 02:00, after Result 3)

Decided after all main results were known, in response to a results audit; every analysis below is
therefore **post hoc** and is reported as such, separately from the pre-registered tests. No
pre-registered verdict is changed by it. Code: `veritas variant`, `veritas.extended`;
driver `veritas-ops/pipeline_ext.sh` (runs after the top-up, on all its checkpoints).

| Addition | Why | How |
|---|---|---|
| Threshold and noise-floor tables, per actor | A 57% harm rate is close to the 50% expected from symmetric noise | shares beyond tau in {0, .005, .01, .02, .05, .1}; tau* = 1.96 x noise SD from the format re-render |
| Within-actor reliability ceiling | Cross-actor disagreement (H1c) is uninterpretable without it | actor 1 re-scores its own checkpoints: exact re-run (test-retest), alternative packet format, paraphrased model-written fields (identifier-preserving; failures excluded and counted), reversed packet order (set level) |
| Placebo items | Separates content from presence/length/slot effects | same-family item from another task (another repository when possible); length-matched neutral filler with the same card header |
| Edit-token AEV | Full-turn AEV averages over tool-call scaffolding and copied context | log-prob of the new text only (`new`) and of changed lines only (`changed`), located in the rendered reference turn (`hfserver.focus_sums`) |
| Actor 3 = Qwen3-8B (base of actor 1), same NF4 precision and XML template | Actor 2 differs in family, size and template at once | `configs/swe_bench_lite_3day_actor3.yaml`; weights pinned (b968826) and sha256-verified (`dl_actor3.sh`) |
| RQ2 as a bounded null | 87% zero deltas | 90% CI vs the pre-registered 0.3 margin (equivalence), non-zero deltas only, branches without credit-cap terminations, edit on a gold-patch file or not, edit-token AEV |
| Secondary RQ1 tests with Holm | the BSG result was one of several exploratory contrasts | Fisher tests: bug-discriminative x valuable, observed vs opinion, low vs high memorization; Holm across the three |
| Probe learning curve | "underpowered" objection | task-grouped CV AUROC at 25/50/75/100% of training tasks, 3 subsamples |

## 14. Second dataset: SWE-smith (decided 2026-11-25 by the user, after the Lite results)

Config `configs/swe_smith_3day.yaml` (study `actor1-swesmith-nf4xml-v1`): the Lite v2 design
unchanged (actors, NF4, template, harness, producers, labels, predictors, statistics), 20
validation checkpoints. Driver `veritas-ops/pipeline_smith.sh`, launched when `pipeline_ext.sh`
finishes; images via `veritas-ops/pull_smith.sh` (after the Lite top-up collection).

- **Contamination screen.** SWE-Lego-Synthetic-Data (actor 1's synthetic SFT data) "is built upon
  SWE-rebench and SWE-smith". Screened by `scripts/swesmith_inventory.py`: 0 shared instances, 0
  shared repository@commit, 41 of SWE-smith's 151 repository names shared (other commits). Only
  the 110 never-shared repositories are eligible. Actor 1 has still seen SWE-smith-style synthetic
  bugs, so SWE-smith is in-distribution in *kind* for actor 1 (stated in the paper).
- **Selection.** `scripts/swesmith_prepare.py`: click, jinja, python-pptx, python-docx, deepdiff,
  parso, patsy, pypika, glom, marshmallow; 10 instances each in salted-hash order; non-empty
  problem statement (2,496 candidates had none), pytest node ids, bug in 1-3 source files.
- **Task construction.** Start state = SWE-smith instance branch ("Bug Patch" + "Remove F2P
  Tests"), checked out by the new `Task.setup` *before* the sandbox erases git history, so no
  other branch (including the clean `main`) is visible to the agent; gold = `git diff
  <branch>~1 <branch>~2` (reverts the bug); test patch = `git diff <branch> <branch>~1`.
- **Checks (click, 10 tasks, 2026-11-25).** All 10 gold patches resolve with every F2P and P2P
  test passing; an empty patch is unresolved; inside the sandbox only one commit (`base`) exists
  and the F2P test files are absent.

## 15. v3: full rerun from the beginning (decided 2026-11-25 ~08:40 by the user)

The user asked for the whole SWE-bench Lite study to be rerun from the start with every issue
fixed. v2 (main run + partial top-up, stopped at 195 tasks on 2026-11-25 08:40 with a clean SIGINT)
is kept unchanged as the second pilot; v3 (`configs/swe_bench_lite_v3.yaml`, study
`actor1-lite-v3`) has the identical configuration with a new study_id, uses the fixed code, and
runs the measurement-validity analyses of section 13 as planned phases
(`veritas-ops/pipeline_v3.sh`, resumable with `veritas-ops/resume_v3.sh`). The paper reports v3.
SWE-smith (section 14) is not started until the user confirms how it should be run.

## 16. v4: harness rebuilt to the actor's training scaffold (decided 2026-11-28 by the user)

The user asked for much better harness engineering after v3 ("the results were not good for
paper"). v3 had stopped on 2026-11-25 15:50 (host reboot) after 130 of 292 tasks; it is kept,
unchanged, as a third pilot. **Nothing in v4 was chosen by looking at any hypothesis result.** The
harness changes below are justified by the actor's published training setup and by harness-level
diagnostics only (resolve rate, termination reasons, format errors); the pre-registered
hypotheses, labels, predictors, validation design and statistics are unchanged.

**Diagnosis (v3, 130 rollouts).** 11 resolved (8.5%; v2: 29/269 = 10.8%), against 42.2% that
SWE-Lego-Qwen3-8B reports on SWE-bench Verified in its own scaffold. Terminations: credit_cap 72
(55%), format_errors 30 (23%), max_steps 23, finished 5. Comparing the harness with the actor's
SFT data (Lego-X/SWE-Lego-Real-Data, 5,009 resolved OpenHands-0.53 trajectories) showed that v1-v3
ran the actor off its training distribution in almost every respect:

| Aspect | v1-v3 (legacy profile) | Actor's training data | v4 (openhands profile) |
|---|---|---|---|
| System prompt | 4-line custom prompt | OpenHands CodeAct prompt + in-prompt function list (one distinct prompt in 2,000 trajectories) | that prompt, byte for byte (`src/veritas/prompts/openhands_system.txt`) |
| Task message | `<issue>...</issue>` | OpenHands `swe_default.j2` (8 phases), repo at `/workspace/<dir>` | `swe_default.j2` verbatim; `/workspace/<dir>` symlinked to `/testbed` |
| Tool-call format | `<tool_call><function=...>` via chat template, `tool` role | bare `<function=...>` blocks in plain assistant text; observations are **user** turns `EXECUTION RESULT of [name]:` | same as training |
| Tools | execute_bash, str_replace_editor, finish | + `think` | + `think` |
| Observation text | `[exit code N]` + output | output + `[The command completed with exit code N.]`, cwd, interpreter; editor messages from openhands-aci | same strings; persistent working directory |
| Chat rendering | XML template, empty `<think>` before the reply | plain ChatML (see check below) | `configs/templates/qwen3_plain.jinja` |
| Turns | max 25 | max 100 (SWE-Lego infer.sh); median 57, p90 84 | max 100 |
| Context | 24,576 tokens | 128k training, final contexts p50 43.5k | 49,152 tokens (GPU limit, below) |
| Reply length | 768 tokens | p99 463 tokens | 2,048 |
| Budget accounting | whole prompt re-charged each step (quadratic) | n/a | incremental: only prompt tokens new since the previous step (what a prefix-cached server computes) |
| Sampling | T 0.7, top-p 0.95 | not published | Qwen3 non-thinking recommendation: T 0.7, top-p 0.8, top-k 20 |

**Chat-rendering check** (`veritas-ops/check_template.py`, 30 random training trajectories, last
assistant turn of a 3-12-turn prefix scored by the actor): mean token log-prob plain ChatML
-0.028, empty think on the scored turn (the v1-v3 rendering) -0.051 (plain higher in 80%), empty
think on every turn -0.031 (57%). Plain ChatML is the training rendering.

**Serving and precision (deviation from D3).** At 100 turns, HF `generate` (batch 1, no cache
reuse between turns) would need about 60 GPU-hours for collection alone. v4 serves actor 1 with
vLLM 0.32 (prefix caching, concurrent agents, 10 GiB CPU KV offload). vLLM 0.32 has no
bitsandbytes NF4, so actor 1 runs with **FP8 weights (online, per-tensor) and FP8 KV cache**.
To keep the actor that acts identical to the actor that values evidence, **AEV scoring also runs
on the same vLLM engine** (teacher-forced `prompt_logprobs`; prompt and reference rendered and
tokenised exactly as the HF server does, `backend.HTTPBackend._score_one_vllm`). Hidden-state
features (RQ3 probe inputs only) come from the HF server in NF4, as before, in a separate
`features` phase (vLLM exposes no hidden states; the two servers cannot share the 16 GB GPU).
Actor 3 (Qwen3-8B) runs on the same vLLM settings with actor 1's YaRN rope scaling copied into its
config, so actors 1 and 3 differ only in the SWE fine-tuning weights. Actor 2 (Qwen2.5-Coder-14B)
does not fit in FP8 and stays NF4 on the HF server with a 24,576-token context; checkpoints longer
than that are reported as not scored. Host constraints met on the way: no C/C++ compiler, so
FlashInfer JIT kernels cannot build (Triton attention backend, PyTorch sampler); online MXFP4
needs a FlashInfer FP4 kernel unavailable on sm_120; SWE-Lego's `config.json` stores
`max_position_embeddings` as a float, which vLLM rejects, so vLLM reads a copy of the config with
integer fields (weights are symlinks to the sha256-verified files).

**Harness smoke (A/B).** `configs/swe_bench_lite_v4_smoke.yaml`: the v4 configuration on 40 of
the 130 tasks v3 collected, compared task by task with v3. It is a harness check only and is not
part of the v4 sample. The first smoke attempts failed on harness bugs fixed before any rollout
finished (backend not given the server config; a lazy-import race in the tokenizer). One more
bug was found in the first transcripts and fixed for the main run: viewing `/workspace` itself, or
files outside the repository (e.g. `/tmp/repro.py`, both used in the training data), returned
"path outside the repository"; such paths now go through the shell and never enter the diff.

**What v4 can and cannot change.** A higher resolve rate gives the pre-registered tests more
power (v2's RQ2 had 87% zero deltas because resolution was rare) and makes the actor's behaviour
representative of its published capability. It does not make any hypothesis more likely to be
supported, and every v4 result is reported whatever its direction, next to the v2/v3 pilots.

**Smoke 1 → context management (2026-11-28).** Smoke 1 (training format, no context management)
stopped after 6 rollouts: 0 format errors in 217 inspected turns (v3: 23% of rollouts ended on
format errors), but 4 of 6 rollouts ended at the 49,152-token limit (context grows about 700
tokens per step and reaches the limit near step 60, the median training trajectory length; the
training scaffold allowed 128k). Resolved: 1 of 6 (v3, same tasks: 1). Two changes followed,
decided on these harness diagnostics only: (1) observation masking at 75% of the context limit,
keeping the last 10 observations (OpenHands `ObservationMaskingCondenser`; Lindenbauer et al.
2025, arXiv 2508.21433, report that masking matches LLM summarisation on SWE-bench Verified at
about half the cost); the task message, the agent's own turns and evidence packets are never
masked, and every masking event is logged in the rollout's events; (2) OpenHands' exact
truncation (30,000 characters with its middle marker; file views clipped at 16,000 characters
with its `<response clipped>` note). Smoke 2 (`actor1-lite-v4-smoke2`, same 40 paired tasks) runs
the final harness; smoke 1 is kept as a record.

**Smoke 2 (final harness), stopped at 15 of 40 paired tasks on 2026-11-28.** Resolved 5/15 (33%)
vs 2/15 (13%) for v3 on the same tasks; v4 solved 3 tasks v3 did not and lost none. Terminations
v4: finished 8, max_steps 7 (v3: credit_cap 7, max_steps 5, format_errors 2, finished 1); empty
final patches 1 vs 4; no context_exceeded, no format_errors. Hidden-state features on the HF NF4
server work for the longest smoke checkpoints (33k-36k tokens, masking regime), about 50 s each,
peak GPU memory 15.9 of 16 GB. Main v4 run launched after this check (`pipeline_v4.sh`).

**v4 run log, label (2026-11-29).** Collect: 291/291 rollouts, 105 resolved (36.1%), 573
checkpoints. Label: 570/573 checkpoints scored; bsg 288/288 tasks. Three label units failed and
were not retried, because `veritas label` exits 0 when units fail, so the pipeline continued:
`pylint-dev__pylint-7114__10__2` (transient `RemoteProtocolError`, the vLLM server dropped one
connection) and `sphinx-doc__sphinx-8595__10__1/2` (`UnicodeDecodeError`: a resolved rollout of
that task committed binary Sphinx build output (`_build/.doctrees/*`), and its diff is one of the
`all_passing` reference patches). Fix in `refset.materialize`: a file that is not UTF-8 text makes
the patch not applicable (`PatchError`), the existing rule for patches that cannot be applied, so
that rollout reference is skipped and the gold reference is kept. It changes no completed unit.
The three checkpoints are reported as missing (0.5% of checkpoints), not imputed. Open
limitation: resolved-rollout references can contain the agent's scratch files (e.g.
`debug_all.py`); not changed mid-run, so that all labels share one reference rule.

**v4 run log, 2026-12-02.** Paused by the user on 11-30 at step 10, resumed 12-02 12:45
(`resume_v4.sh`; ledgers verified). Checks while step 10 ran: no unit errors in the scorer run
(3 checkpoints without evidence items are skipped by design); the three failed label units were
retried (D15); actor 2/3 weight shards complete and untruncated. **Feature extraction memory
(before step 11 started):** v4 checkpoints reach 38,068 prompt tokens, above the 33k-36k smoke
checkpoints that already peaked at 15.9 of 16 GB, so `hfserver._prefix_cache` now encodes the
shared prefix in 4,096-token chunks (`PREFILL_CHUNK`). The KV cache is the same as from one pass;
`tests/test_hfserver.py::test_chunked_prefill_equals_one_pass` checks that scores and features with
7-token chunks equal the one-pass values and a full recomputation. No v4 feature had been computed
before the change, so all v4 features share one code path. The analysis steps 17-21 were dry-run
on a shadow copy of the run (no writes to the run): `analyze`, `paper`, `extended` and `macros` run
on v4 data; `offline report` needs the step-11 features.


**v4 run log, 2026-12-03/04.** Step 10 (actor-1 variants): 6 x 573 units; one
`placebo_length` unit failed on a dropped vLLM connection (`RemoteProtocolError`) and was retried,
0 failed. **Ops bug:** `supervise_v4.sh` and `resume_v4.sh` tested `tmux has-session -t v4`,
which prefix-matches the supervisor's own session `v4sup`, so the supervisor never auto-resumed
after an ABORT; both now use the exact target `=v4`. Steps 11-15: 0 failed units (features
573/573, peak GPU memory 15.9 of 16 GB with chunked prefill). Step 16 (actor-2 cross-label, HF
NF4 Qwen2.5-Coder-14B, 2 workers): 6 units hit the 900 s client timeout (`ReadTimeout`) when two
long checkpoints were queued on the single server. `veritas cross-label` exits 0 with failed
units, so the pipeline went on to step 17; it was stopped before step 17 wrote anything, and
`pipeline_v4.sh` now treats any `"failed": N>0` in a step summary as a failure (except
collect/validate). The 6 units were retried with 1 worker (the timeout is part of the config
digest and was not changed): 4 recovered; `matplotlib__matplotlib-25332__10__2` and
`scikit-learn__scikit-learn-14092__10__2` still exceed 900 s for a single request (contexts near
A2's 24,576-token limit with GPU memory at 15.9 of 16 GB) and are reported as missing actor-2
labels (2/573), not imputed. Steps 17-21 then ran on the complete data.
