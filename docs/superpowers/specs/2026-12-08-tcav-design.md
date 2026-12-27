# TCAV: Twin-Contrasted Action Value — design

Date: 2026-12-08 (updated 2026-12-28). Branch: `tcav-main-track` (from `v4-final-results`), merged
to `main` in PR #1. Preregistration: `2026-12-28-tcav-preregistration-addendum.md`.

## 1. Intent and why

The VERITAS audit (workshop paper, branch `v4-final-results`) showed that gold-likelihood evidence
value (AEV_LL) is reproducible but not valid at coding-agent checkpoints:

- a cross-task placebo scores like the real item (ρ = 0.56);
- re-formatting the same content agrees only at ρ = 0.54;
- the agent and its own base model rank items almost independently (ρ = 0.13);
- executed branches rule out ρ ≥ 0.3 with outcomes (ρ = 0.084);
- the item ranked best resolves no more often than the item ranked worst (40.0% vs 43.3%).

The audit says what *not* to use. Main-track reviewers will ask what to use instead. TCAV answers
that, and asks a question of its own:

> **When a coding agent receives feedback, does it act on the information, or only on the fact
> that feedback arrived?**

For every evidence item, TCAV measures how the agent's **next actions** change under three
main conditions: no feedback, the real item, and an **information twin** (plus a paraphrase of the
real item, used only to measure noise). The twin is identical in task,
checkpoint, family, card format, structure and length, but its decision-relevant facts are replaced
by facts that execution in the sandbox shows are irrelevant to the bug. This splits each item's
effect into a presence part, an information part and noise.

The target is the ICML 2027 main track (decided 2026-12-28; abstract 14 January 2027, full paper
22 January 2027, AoE). The run order and the order of cuts for that deadline are fixed in the
addendum (§5 there). The workshop paper stays as it is.

## 2. Goals, non-goals, anti-goals

**Goals**
1. A per-item estimate of the presence effect and the information effect of evidence, with a
   noise floor, in a multi-turn coding agent.
2. A positive control (gold-hint ladder) showing that the instrument can detect information when
   it exists.
3. A criterion check: the information effect against the 240 executed v4 branches.
4. Generality: at least 3 agents from at least 2 model families, and 2 benchmarks, one of them
   after the models' training cutoffs.
5. A runtime selector trained on the information effect that passes the twin check and is
   evaluated end-to-end on resolve rate against strong baselines.
6. Every number in the paper produced by one command from frozen artefacts, as in v4.

**Non-goals**
- A new likelihood-based score. TCAV measures behaviour; AEV_LL is used only as a baseline.
- New agent implementations, new evidence producers or a new harness. Additional models run inside
  the v4 OpenHands harness (§7).
- Frontier API models **for now**: no API budget. They must stay a configuration change away
  (§7.1), not a code change.
- Changing anything that produced the workshop paper's numbers.

**Anti-goals (failure even if everything runs)**
- Any change to `src/veritas/` modules, `configs/` files or `paper/` files used by the v4 study, except the format fallback in §7, and only with the user's explicit approval of that change.
- Gold-patch information reaching a runtime component (predictor features or the selector).
- Twins that differ from the real item in format, length or genre, so that presence and
  information are confounded again.
- Analysis choices made after seeing the results without being labelled post hoc.

## 3. Constraints

- **Hardware:** one GPU host separate from this laptop (24 GB suffices for A1; Qwen3-Coder-30B-A3B
  and Devstral-Small need at least 48 GB, §7). Nothing local is
  available there; the README stays a self-contained runbook.
- **Compute:** one model resident at a time, served by the existing vLLM scripts and backend.
- **Preregistration:** hypotheses, estimands, thresholds and decision rules are committed in a
  dated addendum before Stage 0b (the first condition contrasts), and again before Stage 1.
  Stage 0a only measures base rates and twin yield.
- **Footprint:** the user reverted a previous large rewrite. New code lives only in
  `src/veritas/tcav/`, `configs/tcav/`, `tests/tcav/` and a README section. Existing modules are
  imported, not edited. If an internal is not reachable as a function, a thin adapter goes inside
  `tcav/`, never a patch to the original module.
- **Novelty check pending:** before any submission, search the literature on corrupted or
  misleading feedback for coding agents (the last Consensus search could not run), and read
  *Hints Help But Do They Teach?*, *Compared to What?* and *Thought Branches* in full.

## 4. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | New phases inside the `veritas` package (`Study`, `cli.py`, `config.py`) | Maximum reuse; but it edits the code behind the workshop numbers and tangles the two efforts |
| **B** | **New subpackage `src/veritas/tcav/` that imports `veritas` as a library and reads v4 checkpoint exports read-only** | Workshop pipeline unchanged; clean reproducibility story; a few thin adapters needed |
| C | Separate repository | Full isolation; duplicates sandbox, harness and grading code |

**Chosen: B.** It keeps the proven pipeline frozen, gives reviewers one command per result, and
lets the pilot start on existing v4 checkpoints.

## 5. Research questions and preregistered hypotheses

| ID | Question | Hypothesis | Decision rule |
|---|---|---|---|
| T1 | Can the instrument detect information? (positive control) | Goal-directed action rate is ordered L3 > L2 > L1 ≈ NONE on the gold-hint ladder | Supported if the L3 − L1 contrast has a task-clustered 95% CI above 0 and the order is monotone. **Stage 0 gate:** if not supported, Stage 1 does not start; extend the horizon (§6.4) and re-pilot. |
| T2 | Do agents use the information in real evidence? | Mean information effect (REAL − TWIN) > 0 for observed families F1–F4, in the on-target stratum (§6.2) | CI above 0 → supported; CI inside ±δ (δ fixed in the addendum) → equivalent to zero; otherwise inconclusive |
| T3 | How much of the effect is presence? | For model-opinion families F5–F6 (on-target stratum), the presence effect exceeds the information effect | Paired difference with a CI excluding 0 |
| T4 | Does AEV_LL track presence rather than information? | ρ(AEV_LL, presence) > ρ(AEV_LL, information) | Difference of dependent correlations, bootstrap CI |
| T5 | Is the information effect valid against outcomes? | ρ(information effect, Δresolved / Δfail-to-pass on the v4 branches) > ρ(AEV_LL, same outcomes), both on the same surviving units (§6.6) | **Secondary** (expected underpowered). Bootstrap CI on the difference; reported with the outcome's seed-to-seed reliability |
| T6 | Does it generalize? | T2's sign holds for each agent and for the post-cutoff benchmark | Per-agent and per-benchmark CIs; heterogeneity reported |
| T7 | Is it useful? | The TCAV selector raises resolve rate over ALL, NONE, RANDOM-same-size and an AEV_LL gate, at equal or lower token cost | Paired, task-clustered comparison on held-out tasks; Holm across baselines |

All hypotheses are fixed before the data they test exist. Organisation by validity facet, as in the
audit, is allowed in the writing, with the preregistered verdicts reported unchanged.

## 6. Measurement design

### 6.1 Unit and conditions

Unit: one evidence item *e* at one frozen checkpoint *t* (a v4-style checkpoint export: messages,
items, snapshot id, agent state). For each unit the agent's next turn is sampled under:

| Condition | Packet delivered at *t* |
|---|---|
| NONE | the harness's neutral message (`NEUTRAL_PACKET` in `evidence.py`) |
| REAL | packet with *e* |
| TWIN | packet with twin(*e*) |
| PARA | packet with a paraphrase of *e* (v4 paraphrase variant), for the noise floor |

Per checkpoint, the **gold-hint ladder** adds three cards in F5 format, rendered by the same
renderer and matched in length: L3 = gold file + gold function, L2 = gold file only, L1 = an
execution-verified irrelevant location (the F5 twin rule, §6.2). All three carry the same fixed
claim template ("The problem is most likely in {location}. Inspect it before editing other files."),
padded to equal length, so they differ only in the location.

All conditions use the v4 renderer, packet token cap, chat template and decoding settings
(temperature 0.7, top_p 0.8, top_k 20 for actor 1). Sample seeds are shared across conditions
(common random numbers), so condition differences are paired.

### 6.2 Information twins

A twin keeps everything except the decision-relevant facts. Each twin is checked by execution in a
restored sandbox at the checkpoint's tree. Items whose twin cannot be built or verified are
**excluded and logged with a reason**, and exclusion rates are reported per family.

**Relevance set.** For each task, the outcome plane computes, once per tree: the gold-patch files
and functions, and the files and functions executed by the FAIL_TO_PASS tests (coverage run in the
sandbox). A location is *irrelevant* if it is in neither.

| Family | Twin rule | Verification |
|---|---|---|
| F5 localization | Replace every location (file, symbol, line) with an irrelevant location of the same kind from the same repository, matching path depth and symbol length where possible. The free-text root-cause claim is rewritten by the actor to describe the twin location (same length, same sentence structure), because the prose itself carries decision-relevant information | Location exists in the tree and is irrelevant; the rewritten claim names no relevant file, symbol or identifier (checked against the relevance set); token length within ±10% of the real item |
| F6 plan | Same substitution and prose rewrite, applied consistently across the plan steps | Same as F5; the plan's structure (number of steps, verbs) is unchanged |
| F1 failing check | Output of a different test that fails at this tree and does not cover any gold function | Re-run confirms the failure and the coverage; output truncated or padded to ±10% length |
| F2 traceback | A real traceback from running such a test | Re-run reproduces it; no frame inside a gold function |
| F3 contrast pair | A failing/passing test pair from non-gold tests | Re-run confirms both outcomes |
| F4 runtime state | Locals captured on the twin test's path | Captured by execution; same number of variables ±1 |

**Strata (preregistered).** F5/F6 items are model opinions and often already point at irrelevant
locations; for those, REAL and TWIN carry the same (no) information and the information effect is 0
by construction. T2 and T3 are therefore reported in two strata fixed before Stage 1: items whose
real location is relevant ("on-target") and items whose real location is not ("off-target"). The
primary T2/T3 test uses the on-target stratum; the off-target stratum is a built-in null check.

The relevance set and the gold patch live only in the outcome plane. Twins are produced offline and
never shown to a runtime predictor as labels.

**Threat:** if few irrelevant failing tests exist, observed-family twins will be sparse. Stage 0
measures twin yield per family before Stage 1 commits to it.

### 6.3 Next-action outcome

Each sample is generated until the agent's first **acting** tool call (view, search, edit, run)
and parsed with the existing `tools.parse_tool_calls`. A `think` call is answered with the harness's
normal think observation and generation continues; a turn without a call gets the harness's normal
no-call reply and generation continues; at most 3 turns and 1,536 new tokens per sample. A sample
that reaches the cap without an acting call is recorded as "no action" (not goal-directed) and the
share of such samples is reported per condition. Each parsed action becomes a record: tool,
target paths, target symbols or line ranges, command.

Primary outcome per sample: **goal-directed**, true if the action's target intersects the gold-patch
files (view, open, search scoped to a path, edit, or a test run whose test covers a gold function).
Secondary outcomes:

- edit line ranges overlapping gold hunks;
- action-type distribution (for the presence effect on *what kind* of thing the agent does);
- parse failures, counted and reported, never silently dropped.

Per unit and condition: N = 16 samples (Stage 0 checks whether 16 is enough by the split-half
reliability of the per-item estimate).

**Ceiling check.** If the agent already works in gold files under NONE, p_NONE is near 1 and every
contrast is squeezed. In the audit, 28 of 30 validated checkpoints had not yet touched a gold file,
so saturation is unlikely, but Stage 0 first measures the NONE base rate (Stage 0a, before the
addendum is frozen; it uses no condition contrasts). If p_NONE > 0.8 at a checkpoint, that
checkpoint is excluded from T1/T2 and counted; the rule is part of the addendum.

### 6.4 Short-horizon extension

On a stratified subset (Stage 1), continue each condition for k = 10 steps from the same checkpoint
using the existing branch machinery (`Agent.run` with a step cap), and record the change in
fail-to-pass pass fraction after the agent's next edit. This connects the next-action outcome to
test outcomes. If T1 fails at the next-action horizon, the pilot is re-run with the k = 10 outcome as primary.

### 6.5 Estimands

For item *e* at checkpoint *t*, with *p_c* the goal-directed rate under condition *c*:

- presence effect = p_TWIN − p_NONE
- **information effect = p_REAL − p_TWIN**
- noise floor = from p_REAL vs p_PARA and from split-half resampling of the 16 samples

Aggregates by family, agent and benchmark use task-clustered percentile bootstrap (5,000 draws).
As a robustness check, a Mantel–Haenszel common odds ratio stratified by unit with a
task-clustered CI (fixed in the addendum, §4 there, before any data; it replaces the mixed-effects
logistic model goal-directed ~ condition × family + (1 | task) + (1 | item), which would need a new
dependency). Equivalence margins and the smallest effect size of interest are fixed in
the preregistration addendum.

### 6.6 Criterion validation

For the 30 validated v4 checkpoints, information and presence effects are computed for the TOP and
BOTTOM items and for the ALL set, and correlated with the 240 existing branch outcomes (Δresolved,
Δfail-to-pass). For ALL, a set-level TWIN-ALL condition twins every item in the packet at once. Units
whose twin cannot be built are dropped, not replaced, and counted. The comparison bar is AEV_LL's ρ
**recomputed on the same surviving units**, not the published 0.084. With about 60–90 units and 2
seeds per arm, T5 is expected to be underpowered; it is preregistered as secondary, and the outcome's
seed-to-seed reliability (audit plan C4) is reported as its ceiling.

## 7. Agents and benchmarks

Each agent needs **its own** trajectories and checkpoints (on-policy), collected with the existing
v4 pipeline and a new config per agent. Checkpoints from actor 1 are reused only for actor 1.

**Tool-call format (decided).** The harness reproduces one format exactly: OpenHands 0.53 with
in-prompt `<function=…><parameter=…>` calls (`agent.profile: openhands`). Qwen3-Coder's native
format is close to it; Devstral's (Mistral function calling) is not. Every new agent runs in the
existing format **behind a format gate**: a smoke run on 20 SWE-bench Lite tasks must show a
format-error share below 5% of turns and at least 4 of the 20 tasks resolved (about half of A1's
36.1% v4 rate; published rates are on other benchmarks and are not comparable).
The smoke numbers are reported in the paper as evidence that the agent is not off-distribution. An
agent that fails the gate gets a native function-calling profile; that is the only case in which an
existing module (`agent.py`, `config.py`) may be edited, additively, with the v4 code path and all
v4 tests unchanged, and only after the user approves that specific change. If the fallback is not
approved, the agent is replaced by the 14B fallback.

| Agent | Family | Why | Serving (decided 2026-12-09, larger GPU) |
|---|---|---|---|
| SWE-Lego-Qwen3-8B (A1) | Qwen3, SWE-tuned | The audit's agent; reuses v4 checkpoints | vLLM FP8, as in v4 |
| Devstral-Small-2507 (24B) | Mistral, OpenHands-trained | Different family; trained in the same scaffold | vLLM FP8, 49,152 context; chat endpoint (no HF tokenizer): no AEV_LL labels, no GATE |
| Qwen3-Coder-30B-A3B | Qwen3 MoE, coder | Larger scale; the audit's preregistered A2 that did not fit 16 GB | vLLM FP8, 49,152 context, same path as A1 (labels possible) |
| Fallback | Qwen2.5-Coder-14B | If an agent fails the format gate and the native profile is not approved | as in the audit |

Implementation: study configs `configs/swe_bench_lite_v4_{qwen3coder30b,devstral}.yaml`, TCAV
configs `configs/tcav/stage1_{qwen3coder30b,devstral}.yaml`, the `format-gate` phase, and PARA
paraphrases made in the twins phase with the v4 procedure (`twins.generate_paraphrases`).

### 7.1 Swapping in other models later (decided)

TCAV talks to models only through the existing `Backend` protocol (`generate`, `count_tokens`,
`info`). Next-action sampling needs no log-probabilities, so any model behind an OpenAI-compatible
endpoint works. `BackendConfig` already has `kind: openai`, `base_url`, `model` and `api_key_env`.
Adding a frontier agent later is therefore one new YAML in `configs/tcav/` and no code change. Two
rules keep this true:

- no TCAV module imports `HTTPBackend`, `HFModel` or vLLM-specific code; the backend is built from
  the config by the existing factory;
- every model-dependent setting (decoding, stop strings, context length, tool-call profile) is read
  from the config, never hard-coded.

A test builds TCAV phases against `FakeBackend` only, which enforces the first rule.

Benchmarks:

- **SWE-bench Lite**, the existing tasks and gold validation;
- **SWE-rebench-V2**, Python tasks created on or after 2025-05-01 (193 tasks after filters, A1's
  training ids excluded), which removes the contamination objection.

SWE-smith is optional and stays out of scope unless Stage 1 finishes early.

## 8. Selector (Stage 2)

- **Target:** the predicted information effect of an item, from runtime-legal features only (item
  family, basis, length, location overlap with files the agent has touched, agent state, recent
  log-probabilities, hidden-state change), reusing `features.py` where possible.
- **Learner:** a contextual bandit with a surrogate reward. The predicted information effect is
  the cheap signal; k-step branch outcomes on a sample of decisions are the true reward
  (surrogate-reward bandits, Sridhar et al. 2026).
- **Acceptance check before end-to-end evaluation:** on held-out checkpoints, the selector must
  choose real items over their twins beyond the noise floor.
- **End-to-end evaluation (T7):** full rollouts on held-out tasks with the selector vs ALL, NONE,
  RANDOM-same-size and an AEV_LL gate, for each agent, with the same token cap and budget.

## 9. Architecture

### 9.0 Where the v4 data is found (decided)

TCAV never takes a free-form path to v4 data. A TCAV config names the **v4 config file**
(`source.config: configs/swe_bench_lite_v4.yaml`), and the v4 run directory is resolved exactly as
the v4 pipeline resolves it (`load_config(...).run_dir`, i.e. `runs/<study_id>` relative to the
repository root, git-ignored). TCAV writes only to its own run directory, `runs/tcav/<tcav_id>/`,
and opens v4 files read-only. An optional `source.run_dir` override exists for a host where the
v4 run was copied elsewhere; preflight records which path was used.

### 9.0.1 Preflight (decided)

Where the v4 artefacts live is not known from this machine: the v4 configs describe a 16 GB GPU,
the current host has 24 GB. The first command on the GPU host is
`python -m veritas.tcav preflight --config configs/tcav/stage0_a1_lite.yaml`, which checks, without
changing anything:

1. the v4 run directory exists and its ledger verifies (`veritas status` logic);
2. the checkpoint exports, labels and validation branch records named in the config are present;
3. for each needed checkpoint, the snapshot image exists, or the base image is present so the
   rebuild fallback (§9.3) can reproduce the exact `tree_hash`;
4. the model weights and the vLLM server for the configured agent are reachable, and the context
   length fits in the measured KV cache.

It writes `preflight.json` and exits non-zero on any failure, naming what is missing. If the v4 run
directory is absent altogether, Stage 0 starts with new A1 rollouts from the v4 config (about the
cost of the v4 collection phase) instead of reusing checkpoints; no other part of the design changes.

### 9.1 Package layout

```
src/veritas/tcav/
  __init__.py
  __main__.py    entry point: python -m veritas.tcav <phase>
  config.py      TcavConfig (pydantic): source run dir, agent, conditions, N, horizon, seeds, caps
  preflight.py   read-only availability and fidelity checks (§9.0)
  relevance.py   gold files/functions + coverage of FAIL_TO_PASS tests per tree (outcome plane)
  twins.py       twin builders per family + verification; TwinResult(item, twin, ok, reason)
  ladder.py      L3/L2/L1 cards in F5 format
  conditions.py  build the packet for NONE/REAL/TWIN/PARA/ladder via the v4 renderer
  sample.py      next-turn sampling with common random numbers; k-step continuation adapter
  actions.py     parse a turn into an Action record; goal-directed and secondary outcomes
  estimands.py   per-unit effects, bootstrap aggregates, mixed-model robustness
  criterion.py   join with v4 branch outcomes; correlations vs AEV_LL
  selector.py    features, bandit, twin-acceptance check (Stage 2)
  analysis.py    report.json + report.md; LaTeX macros for the paper
  cli.py         phase dispatch: preflight, relevance, twins, sample, estimate, criterion, select, report
configs/tcav/     one YAML per (agent, benchmark, stage)
tests/tcav/       unit + end-to-end tests with the existing fake backend
```

Entry point: `python -m veritas.tcav <phase> --config ...` (a `__main__.py` inside `tcav/`). No
existing file, including `veritas/cli.py` and `pyproject.toml`, is edited.

### 9.2 Data flow

```
v4 run dir (read-only)          tcav run dir
  checkpoint exports ─────────► relevance  ─► twins ─► conditions ─► sample ─► actions
  labels (AEV_LL)  ───────────────────────────────────────────────────────────┐   │
  validation branches ─────────────────────────────────────────────► criterion ◄──┤
                                                                     estimands ◄──┘
                                                                     analysis ─► report, macros
```

Phases are resumable units written with the existing ledger and `atomic_write_json`, like the v4
`Study` phases. Every artefact carries the hash of its inputs (source export, config digest, model
revision) so that a changed input invalidates downstream artefacts.

### 9.3 What is reused from `veritas`

Sandbox restore (`restore_sandbox`; if a v4 snapshot image is missing, a fallback rebuilds the
checkpoint tree from the task's base image plus the exported `diff`, and refuses to continue unless
the tree hash equals the export's `tree_hash`), producers (for observed-family twins), renderer and packet
building, `HTTPBackend.generate`, `tools.parse_tool_calls`, grading, ledger and `util` helpers,
`stats` bootstrap helpers, and the v4 configs for harness and decoding settings.

## 10. Stages and gates

| Stage | Scope | Rough compute (to be measured in Stage 0) | Gate to next stage |
|---|---|---|---|
| 0 Pilot | preflight; 0a: NONE base rate and twin yield (no contrasts), then the addendum; 0b: A1 on v4 SWE-bench Lite checkpoints; 50 F5/F6 items + ladder on 25 checkpoints; N = 16; twin yield measured for F1–F4 on 20 checkpoints | a few GPU-hours | T1 supported; split-half reliability of the per-item estimate reported; twin yield ≥ 50% for at least F1 or F2 |
| 1 Study | All A1 items; observed-family twins; criterion check; k-step subset; then Devstral and Qwen3-Coder on their own checkpoints; A1 on SWE-rebench-V2 | days per agent, dominated by trajectory collection | T2–T6 analysed; results stable to the robustness check |
| 2 Selector | Train and evaluate the selector on held-out tasks | days | T7 |

Preregistration: the spec asked for an addendum before Stage 0b (T1, gate, N, outcome definition)
and another before Stage 1 (T2–T7, margins, exclusions). For the ICML schedule both are fixed in one
addendum committed before any TCAV data (`2026-12-28-tcav-preregistration-addendum.md`).

## 11. Testing

- **Unit:** twin verification rejects relevant locations and over-length twins; the action parser
  handles every OpenHands tool format seen in v4 transcripts; estimands match hand-computed values
  on synthetic samples; common random numbers give identical samples when the packets are
  identical.
- **End-to-end:** with the existing fake backend and a tiny repository fixture, `python -m veritas.tcav`
  runs all phases and produces a report.
- **Guard:** a test fails if any runtime feature or selector input reads a field from the outcome
  plane (relevance set, gold patch), mirroring the v4 test
  `test_feature_columns_never_name_outcome_plane_quantities`.
- Existing v4 tests must pass unchanged.

## 12. Reviewer objections and answers

| Likely objection | Answer in this design |
|---|---|
| "All negative; maybe the instrument can't detect anything." | Gold-hint ladder (T1) as a positive control, and a Stage 0 gate on it |
| "Placebo from another task differs in many ways." | Twins differ only in the truth of the facts; same task, format and length; verified by execution |
| "Next action is a proxy." | k-step continuation with test outcomes (§6.4); criterion check against 240 executed branches (T5) |
| "One 8B model." | Three agents, two families, 8B–30B, each on its own trajectories, each passing a format gate whose numbers are reported |
| "Benchmark contamination." | SWE-rebench-V2 tasks after the training cutoff |
| "Gold leaks into the method." | Gold and coverage only in the outcome plane; a test enforces it |
| "So what? Does it help?" | Selector evaluated end-to-end on resolve rate vs four baselines (T7) |
| "Garden of forking paths." | Dated preregistration addenda; post-hoc analyses labelled |
| "No frontier models." | **Not answered** by this design: no API budget. Stated as a limitation; the 8B → 30B scale trend is reported instead. |
| "Each piece exists." | Novelty claimed only for the combination and the question; related work positions it against counterfactual prompting, resampling and hint studies |

## 13. Novelty position (checked 2026-12-08)

Searches: 7 Consensus searches (about 80 papers) and 3 extended web searches. "Not found" means not
found in these searches, not proven absent. Closest prior work:

| Work | What it does | Difference from TCAV |
|---|---|---|
| *The Idea Gap* (arXiv 2612.08999) | Same-length placebo to separate content from presence of guidance for agents in games | Cross-content placebo, not a same-task twin; games, not coding; no per-item value |
| *Plans Don't Persist* (arXiv 2606.22953) | Frames presence vs content for plans in context management; controls planned, not run | Not run; no execution-verified twins |
| *XYEval* (arXiv 2609.23939) | Injects misleading suggestions into SWE-bench problem statements | Misleading task text and success outcome, not per-item tool feedback with a twin contrast |
| *Hints Help But Do They Teach?* | Unrelated hints rescue code-generation failures; shared activation direction | Single-turn code generation; unrelated (not matched) hints |
| *BSG-VA* | Attention-matched reminder control for bug-contrast feedback in repair agents | One feedback type; arm-level, not per-item |
| *Do LMs Prefer Better Demonstrations…* | Likelihood-based selection follows surface tokens; content-free calibration insufficient | In-context demonstrations, not agent evidence |
| SHERLOC, Loc2Repair | Mask or inject file-level localization and measure repair | Masking or correct hints, not matched wrong-location twins |
| ContextPilot, AdaCoM, ContextCurator | RL context management for agents | Train on task reward, no presence/information check |

**Defensible claim.** First per-item decomposition of evidence effects in coding agents into
presence and information, using **same-task, execution-verified twins** and next-action resampling,
with a gold-hint positive control; and the first test of whether a widely used context-utility
training label (AEV_LL) tracks presence rather than information (T4). T4 is unique to this
programme because it builds on the audit.

**Not claimed:** placebo or counterfactual controls as such, resampling, or RL context selection.

**Required before submission:** read the full texts of *The Idea Gap*, *Plans Don't Persist*,
*XYEval*, *Hints Help But Do They Teach?* and *Compared to What?*; repeat the search within two weeks
of submission, since the area moves monthly.

## 14. Threats and limits

- FP8 weights and FP8 KV cache for every agent (§7) may change behaviour relative to bf16; the
  format-gate numbers are reported per agent.
- Twin yield for observed families may be low (§6.2); Stage 0 measures it.
- "Goal-directed" depends on the gold patch's file choice; agents may fix the bug elsewhere. k-step
  outcomes and branch validation check this.
- Most v4 checkpoints are early in the trajectory; Stage 1 adds later checkpoints for the new
  agents by allowing more checkpoints per rollout.

## 15. Left to the builder

Exact module internals and function signatures; how coverage is collected in the sandbox (pytest
plugin or `sys.settrace`); the YAML schema details; file naming inside the run directory; how the
k-step continuation adapts `Study._branch` without editing it.
