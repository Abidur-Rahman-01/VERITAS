# VERITAS: answers to the reviewer's questions

This document answers the 15 reviewer questions about the VERITAS paper. It also describes the dataset and
everything else the study used.

**Sources.** All numbers come from the v4 run, through the generated macros: `paper/generated/numbers.tex`
(main study) and `numbers_pilot.tex` (pilot), plus the deviation log `paper/generated/deviations.tex`.
There are two drafts:

| Draft | Title | Target |
|---|---|---|
| `paper/main.tex` | *Does Gold-Patch Likelihood Measure Evidence Value for Coding Agents?* | Empirical Software Engineering |
| `paper/arxiv/main.tex` | *Placebo Evidence Scores Just as Well* | arXiv; reorganised by validity facet |

The data and the numbers are the same in both drafts.

---

## 0. The answer to the reviewer in one paragraph

The reviewer is right. The paper opens with a **practical problem**: which evidence should a coding agent
receive? But it investigates a **measurement problem**: can the score that the field uses to answer that
question be trusted? The study answers the measurement problem, and the answer is no. It does not answer the
practical problem, and it should not claim to. The fix is mostly a matter of framing:

- State the practical problem as the **motivation**.
- State the measurement problem as **the research problem**.
- Turn the old prediction and gating RQ into an **implication** of the research problem.
- Add the two control experiments that show the validity protocol can tell a valid label from an invalid one.
  These are the gold-location ladder and the GOLD-HINT branch arm (§5).

The reviewer's comment that "RQ2 is good" fits this reading. RQ2, the executed-branch test, is the core of
the measurement study.

---

## 1. The study at a glance

| Item | Value |
|---|---|
| Question | Is gold-likelihood utility (AEV_LL) a valid measure of the value of one evidence item at a checkpoint of a multi-turn coding agent? |
| Actor (A1) | SWE-Lego-Qwen3-8B (Qwen3-8B fine-tuned on agent trajectories for issue resolution) |
| Benchmark | SWE-bench Lite, 291 of 300 tasks (11 repositories after gold validation) |
| Harness | Reproduction of the OpenHands 0.53 CodeAct scaffold that A1 was trained in |
| Scale | 291 rollouts → 573 checkpoints → 1,274 evidence items; 240 executed branch rollouts |
| Controls | Exact re-run, re-format, paraphrase, cross-task placebo, length-matched filler, two other actors |
| Preregistration | Design document committed before data collection; 16 logged deviations (D1–D16) |
| Outcome | Negative: the score is format-sensitive, dominated by the checkpoint, actor-specific beyond its noise, and not linked to executed outcomes at the preregistered strength |

---

## 2. Dataset and experimental material, in full

### 2.1 Tasks

| Step | What | Count |
|---|---|---|
| Source | SWE-bench Lite: real GitHub issues from 12 Python repositories, 2023 | 300 tasks |
| Gold validation | The gold patch is applied in our sandbox and graded with the hidden tests. Tasks whose gold patch does not resolve are dropped; tasks that need the network are excluded because the sandbox runs with `--network none` | **291 tasks**, 11 repositories |
| Collection | One rollout per task, one seed | 291 rollouts |

**Preregistered dataset vs. dataset as run (deviation D1).**

| | Preregistered | As run |
|---|---|---|
| Dataset | SWE-rebench-V2 Python tasks created on or after 2025-05-01, which is after A1's training cutoff, with A1's training ids removed | SWE-bench Lite |
| Size | 193 tasks in 115 repositories | 291 tasks |
| Why changed | — | Compute and time budget; the images were available locally |

Consequences of D1:
- **Contamination is the main threat.** SWE-bench Lite predates the actors' training data, so the actor may
  have memorised gold patches.
- **Control used.** Tasks are split at the median of log p(gold edit | issue withheld). Harm is 21% on the
  less-memorised half and 23% on the more-memorised half (Holm p = 0.83), so memorisation does not create
  harm in this run.
- **Still open.** Running the post-cutoff dataset is planned work (M2).

### 2.2 Actors (the models whose likelihood defines the score)

| Actor | Model | Precision / serving | Role |
|---|---|---|---|
| A1 | SWE-Lego-Qwen3-8B | FP8 weights and KV cache, vLLM. Hidden states for the predictors come from the same weights in NF4 on Hugging Face, because vLLM does not expose them (D14) | Acts and scores. The actor that acts is the actor that values evidence |
| A2 | Qwen2.5-Coder-14B-Instruct | NF4, 24,576-token context | Re-scores the frozen checkpoints only. It covered 516 of the 1,274 items, because longer checkpoints did not fit its context |
| A3 | Qwen3-8B, the base model of A1 | Same settings as A1 | Re-scores all 1,274 items. A1 and A3 differ **only** in the agent fine-tuning |

The preregistered A2 was Qwen3-Coder-30B-A3B. It did not fit the 16 GB GPU (D9).

### 2.3 Harness and rollouts

**Harness.**
- OpenHands 0.53 CodeAct, reproduced: system prompt and task template verbatim, function calls as plain
  text, tool output returned as user turns.
- Tools: shell, file editor, think, finish.
- Limits: 100 steps, 2,048 tokens per reply, a 49,152-token context.
- Context management: when the context reaches 75% of its limit, older tool outputs are masked and the last
  ten are kept. The task, the agent's own turns and evidence packets are never masked.

**Rollout outcomes.**
- A1 resolved 105 of the 291 rollouts (**36.1%**). For comparison, SWE-Lego reports 42.2% on SWE-bench
  Verified in its own scaffold; the two numbers are not directly comparable.
- Rollouts ended with `finish` (154), at the step cap (132) or at the context limit (5). None ended on
  format errors or on the cost budget.
- **No evidence is delivered during collection** (NONE harness), so no evidence policy affects the saved
  states.

### 2.4 Checkpoints

- A checkpoint fires when the repository tree changes, at most two per rollout.
- At each checkpoint the full state is exported: the conversation, a workspace snapshot and the remaining
  credits. The agent can later be continued from exactly that state.
- 573 checkpoints were exported and all 573 were labelled. Of these, 570 carry at least one evidence item,
  and 566 carry at least two families.
- **Limitation.** At 28 of the 30 validated checkpoints, the agent had not yet edited any file of the gold
  patch. The checkpoints are therefore mostly early in the trajectory.

### 2.5 Evidence items (what is being valued)

Six families. Each item is tied to the exact tree hash and environment hash it was produced on, and is
rendered by one common renderer under a 1,500-token packet cap.

| Family | Content | Basis | Items | Harm rate, AEV_LL ≤ 0 |
|---|---|---|---|---|
| F1 failing check | Which targeted test or compile check fails | observed | 101 | 27% |
| F2 traceback | Last frames and the error message | observed | 29 | 41% |
| F3 contrast pair | A failing test next to its nearest passing neighbour | observed | 6 | — (too few) |
| F4 runtime state | Local variables on the failing path | observed | 5 | — (too few) |
| F5 localization | Suspected location, written by A1 | model opinion | 565 | 20% |
| F6 plan | Suggested next steps, written by A1 | model opinion | 568 | 21% |
| **Total** | | | **1,274** | **21.7%** |

**Important.** 1,133 of the 1,274 items (89%) are A1's own opinions. Only 141 (11%) are observed runtime
evidence. This is the strongest objection to generalising the conclusions to "harness evidence" (§5).

### 2.6 The score under test: AEV_LL

```
AEV_LL(S | t) = max over references r of  [ log p(r | h_t + packet(S)) − log p(r | h_t + neutral packet) ] / |r|
```

| Symbol | Meaning |
|---|---|
| `h_t` | The conversation at checkpoint t |
| `r` | A reference fix rendered as the edit-tool calls that turn the current tree into the reference tree. The reference set is the gold patch plus every patch from a resolved rollout |
| Neutral packet | The message the harness sends when it delivers nothing, so both conditions are ones a deployed harness could produce |

What is computed:
- AEV_LL for every family subset (2^6 = 64), for every single item and for every leave-one-out set.
- From the subset table: exact Shapley values per family, the interaction AEV(all) − Σ AEV(single), and the
  best subset.
- **Harmful** means AEV_LL ≤ 0. This is the preregistered rule.

AEV_LL is pointwise CXMI (Fernandes et al.). The paper does not claim the estimator as new.

### 2.7 Re-measurements and controls (post hoc measurement-validity extension)

| Variant | What changes | What it isolates |
|---|---|---|
| Exact re-run | Nothing | Determinism of the labelling path |
| Re-format | Packet wording and card format; same content | Format sensitivity; gives the noise floor σ |
| Paraphrase | Model-written fields paraphrased by A1. 69 of 1,274 paraphrases that dropped an identifier, path or number were discarded | Content kept, wording changed |
| Packet order reversed | Order of the items in the packet | Order sensitivity (set-level noise) |
| Cross-task placebo | A same-family item from a different task, in another repository when possible | Whether the score depends on **content** |
| Length-matched filler | Neutral filler of the same token length under the same card header | Effect of a card's presence, length and slot |
| Edit-token AEV | Reference restricted to new code or changed lines | Dilution by tool-call syntax and copied context |

### 2.8 Executed branches (the criterion: what the agent actually does)

**Design.**
- 30 labelled checkpoints, sampled stratified by item value.
- Each checkpoint is restored from its snapshot and continued under four arms:
  - **NONE:** neutral packet;
  - **TOP:** the item with the highest single AEV_LL;
  - **BOTTOM:** the item with the lowest;
  - **ALL:** every item.
- 2 seeds per arm, so 30 × 4 × 2 = **240 branches**.

**Outcomes.**
- AEV_RO = resolve rate under the arm − resolve rate under NONE. This gives **90 arm–checkpoint pairs**
  (TOP, BOTTOM and ALL against NONE).
- A secondary outcome was declared on 2026-11-24, before any branch ran: the change in the fraction of
  fail-to-pass tests that pass.

### 2.9 Predictors (the "can we gate delivery?" part)

**Features**, all available at runtime:

| Group | Content |
|---|---|
| Item | Family, observed vs. opinion, length, location overlap |
| State | Step, remaining credits, diff size |
| Log-probability | The agent's recent token log-probabilities |
| Hidden state | Change in the hidden state at 25/50/75% depth when the item is added |

**Models and evaluation.**
- Models: logistic regression, MLP and gradient-boosted trees.
- Validation: task-grouped 5-fold cross-validation, with leave-one-repository-out as a sensitivity check.
- Eight baselines: Maniple-style, item-only, length-only, the agent's own log-probability (AgentStop-style),
  self-judge, a SHERLOC-style verifier, random scoring, and shuffled labels.

**Policies.** Because every checkpoint has AEV_LL for all subsets, any delivery policy can be valued
**exactly offline**, in AEV_LL units. This replaced the preregistered RQ4 confirmation rollouts (D10).

### 2.10 Pilot run and the prepared replication

**Pilot.** The same weights and tasks in a simpler harness (custom prompt, XML tool calls, 25 steps, NF4):

| Quantity | Pilot |
|---|---|
| Rollouts | 269 |
| Resolved | 10.8% |
| Checkpoints / items | 155 / 364 |
| Rollouts ended on the cost cap | 133 |
| Rollouts ended on format errors | 70 |

The actor was running outside its training format. The harness was rebuilt after these diagnostics (D13).
The pilot is reported, not hidden.

**SWE-smith replication.** Screened for overlap with A1's training data (41 repositories excluded; 10
repositories × 10 instances fixed) but **not run**. No result is reported.

### 2.11 Statistics

- **Confidence intervals:** percentile bootstraps (2,000–5,000 draws) that resample whole tasks or
  repositories.
- **Verdicts are mechanical:**
  - *supported* when the interval clears the threshold;
  - *not supported* when it excludes it;
  - *inconclusive* otherwise.
- **Exploratory tests:** Holm-corrected.
- **RQ2:** also reported with an equivalence test (TOST via the 90% CI).

---

## 3. The central distinction the reviewer asks for

| | Practical problem | Measurement problem |
|---|---|---|
| Question | Which evidence should a coding agent receive at this state? | Can we trust the score assigned to a piece of evidence? |
| What answers it | A selection policy evaluated by **executed resolve rate at matched budget** | Validity tests of the **score**: reliability, content specificity, invariance, criterion agreement |
| Unit of success | Resolved tasks per credit | Agreement of the score with itself, with placebos, with other actors and with outcomes |
| What VERITAS does | Motivates the study. The only experiment on it is the offline gate, which is evaluated *in the score's own units* | **This is what the study investigates** (RQ1, RQ2, H1c) |
| Answered? | No | Yes: the score is not trustworthy as an item-level label at agent checkpoints |

The two are linked by one assumption: **the field answers the practical problem by training selectors on the
gold-likelihood score**. Examples are REPLUG, Atlas, FILCO, RLCoder, CodeFilter and RepoShapley. If the score
is invalid, selectors trained on it inherit the flaw. That is the bridge sentence the paper needs, and it
makes the measurement problem a *prerequisite* of the practical one, not a different topic.

---

## 4. Answers to the 15 questions

### Research novelty and problem formulation

**Q1. Have any previous studies investigated gold-likelihood utility in coding agents?**

To our knowledge, **no study has validated it inside a multi-turn coding-agent trajectory**. The closest work
differs in the unit, the setting or the label:

| Work | What it does | Difference from VERITAS |
|---|---|---|
| CodeFilter; RepoShapley; RLCoder | Use likelihood-based utility (RepoShapley adds exact Shapley values) to filter or reward code context | Single-turn repository-level **code completion**; the label is used, not validated |
| REPLUG; Atlas; FILCO | Train retrievers or select spans with the gold-output likelihood | Text QA, single turn |
| Parasaram et al. 2025 (Maniple) | Fact selection for program repair; set value is non-monotone | Single-turn; the outcome is a test-validated patch, not a likelihood label |
| Bridge Evidence (Mukhopadhyay et al. 2026) | Static retrieval utility does not predict causal utility in **agentic search** | Not coding, not the likelihood training label, and it does not explain *why* |
| Zhang et al. 2026 | Passage utility is specific to the reading model | QA, not agents; no noise ceiling |

**What is new** is the item- and checkpoint-level audit of the score inside a coding agent, with re-render,
placebo and cross-actor controls and executed branches.

**What is not new**, and must not be claimed:
- the estimator (CXMI);
- Shapley attribution;
- branching.

Verify every 2026 reference before submission. The external-review report flagged some of them as unverified.

**Q2. Why should actor-specific utility be considered a measurement failure?**

**On its own, it should not.** AEV_LL is defined relative to an actor, so some disagreement between actors is
expected and is not a flaw. The paper should say exactly this. Actor-specificity becomes a problem only under
two conditions, and the data meet both:

1. **The disagreement is larger than the score's own noise.**
   - A1 agrees with itself under re-formatting at ρ = 0.54 [0.48, 0.60].
   - A1 agrees with its own base model A3 at only ρ = 0.13 [0.05, 0.21]; 0.23 after disattenuation.
   - A1 agrees with A2 at ρ = 0.07 [−0.05, 0.20].
   - A1 and A3 differ only by the agent fine-tuning, so the fine-tuning alone changes which items the score
     prefers.
2. **The score is used as if it were a property of the item.** In practice, labels are computed with one
   model (often a cheaper or base model) and used to train selectors for another. Under that use, a score that
   does not transfer is a failure of **portability**, not a bug in the formula.

**Precise wording for the paper:**

> "Actor-specificity is not itself a validity failure; it is a failure of invariance that matters when a label
> computed by one scorer is used to select evidence for another actor."

Also report that the actors agree on **how much** evidence hurts (harm rates of 21.7%, 21.1% and 20.7%) but
not on **which** items hurt.

**Q3. Does formatting change only the measurement, or can it genuinely change agent performance?**

**The study cannot answer this, and the paper must say so.**

What was measured:
- Formatting changes the **score**: re-formatting the same content agrees with the original at ρ = 0.54, and
  the sign of the score agrees on only 78% of items.
- Formatting can also change **behaviour**. Prompt-format sensitivity is well documented in general.

What was not measured:
- No branch was run with the same content in two formats. Whether the format effect on the score matches a
  format effect on behaviour is therefore untested.

**Experiment that answers it.** Add branch arms *ITEM-format-A* and *ITEM-format-B* (same content) at the
validated checkpoints:

| Result | Reading |
|---|---|
| The score changes but Δresolved does not | Measurement artifact |
| Both change in the same direction | Genuine format effect, which the score tracks |
| Both change, in different directions | The score mis-tracks a genuine format effect |

Until then, write: "re-formatting changes the label; whether it changes behaviour was not tested."

**Q4. How do you distinguish genuine state-dependent usefulness from measurement artifacts?**

Genuine state-dependent usefulness has to meet four tests. An artifact fails at least one of them.

| Test | Genuine usefulness | Artifact | VERITAS result |
|---|---|---|---|
| **Reliability**: survives a meaning-preserving re-render | Item values lie beyond the noise floor τ* = 1.96σ | Values lie inside the noise floor | σ = 0.074 per token, so τ* = 0.145, about 6× the median item value (0.025). Beyond it, only 5.7% of items help and 0.2% harm |
| **Content specificity**: real item > placebo at the same checkpoint | The real item scores higher | A placebo scores the same | A cross-task placebo scores *slightly higher* than the real item (content effect −0.0092 [−0.0154, −0.0035]). The real item wins at only 47% of items. Real and placebo correlate at ρ = 0.56, as high as the re-render (0.54) |
| **Criterion**: predicts executed outcomes | ρ(score, Δresolved) > 0 | No link | ρ = 0.084 [−0.13, 0.29]; TOP 40.0% vs. BOTTOM 43.3% resolved (McNemar p = 0.75) |
| **Invariance**, relative to noise | Actors agree up to their noise | Actor disagreement exceeds the noise | A1–A3: 0.13 against a within-actor ceiling of 0.54 |

**Verdict from the current data.** The state dependence is mostly **checkpoint receptiveness to any card**:
the score is high when the checkpoint responds to any plausible card. It is not a property of what the card
says.

**Two caveats the paper must keep:**
- The result fits a **content-blind score** and **content-poor evidence** equally well, because 89% of items
  are the actor's own plans and localizations. The gold-location ladder (§5, N2) separates the two.
- Whether receptiveness itself predicts behaviour (planned analysis C7) has not been computed.

### Research problem and contribution

**Q5. Which evidence should we provide?**

**This study does not answer that question, and the paper should not claim to.** What the data allow:

- **No selector beats delivering everything, even in the score's own units.**

  | Policy | Value (AEV_LL units) |
  |---|---|
  | ALL | 0.046 [0.038, 0.054] |
  | Probe gate | 0.039 [0.031, 0.047] |
  | Random gate, same size | 0.038 [0.031, 0.045] |
  | Oracle subset | 0.075 [0.065, 0.087] |

- **In executed branches,** the item the score ranks best was not more useful than the item it ranks worst.
- **Under the score,** the best set is a proper subset at 60.8% of multi-family checkpoints. But that preference
  lies inside the score's noise and does not transfer to outcomes, so it cannot guide delivery.

**Practical recommendation that the data support:** do not select evidence with a gold-likelihood label until
it has been checked against executed behaviour in the deployed harness. Answering "which evidence" requires a
different experiment: arms that select evidence and are compared on resolve rate at a matched budget (the
preregistered RQ4, which was not run, D10).

**Q6. Can we trust the score assigned to the evidence?**

**No, not as an item-level label at agent checkpoints.** This is the question the study answers. Five
measured reasons:

1. **Format-sensitive.** ρ = 0.54 under re-formatting; sign agreement 78%.
2. **Inside its own noise.** Only 5.7% of items help and 0.2% harm beyond the noise floor.
3. **Not about content.** An unrelated-task placebo scores as high as the real item, ρ = 0.56.
4. **Not invariant.** ρ = 0.13 with the agent's own base model.
5. **Not linked to outcomes at the preregistered strength.** ρ = 0.084; the 90% CI [−0.10, 0.26] excludes
   0.3. This is a *bounded* null: 83% of resolution deltas are exactly zero, so the test rules out a moderate
   link, not a weak one.

What can be trusted:
- The labelling path is deterministic (exact re-run ρ = 1.00).
- Paraphrasing that keeps the card format is fairly stable (ρ = 0.81).

**Q7. Are you introducing one practical problem but investigating a different research problem?**

**Yes, in the current drafts.**

- **Where it shows.** The introduction opens with "which evidence to deliver", but RQ1–RQ2 and H1c test the
  score.
- **The worse draft.** `paper/main.tex` makes it worse by keeping "RQ3 (prediction): can harm be predicted …
  well enough to gate delivery?" as a full research question.
- **Partly fixed.** `paper/arxiv/main.tex` already moves that question to "Implication".

The fix, without new data:
1. Introduction, paragraph 1: the practical problem, stated as motivation only.
2. Paragraph 2: the bridge, "selectors are trained on gold-likelihood labels, so the label's validity is a
   prerequisite".
3. Paragraph 3: the research problem, "is the label valid at agent checkpoints?"
4. Present all RQs as validity facets (§4, Q10). Present gating as an implication, evaluated under the label.
5. Remove "decide what to deliver" from the contribution list and the README. The VERITAS README still
   describes a gating system (GATE arm, RQ4 confirmation) that the paper did not run.

### Research questions and hypotheses

**Q8. What problem are you going to solve?**

> Gold-likelihood utility is used to label evidence for training context selectors, but its validity inside
> multi-turn agent trajectories has never been tested. We test whether it is a valid measure of the value of
> one evidence item at a coding-agent checkpoint, and we provide a protocol for testing such labels.

**Q9. What is your hypothesis?**

**Central hypothesis**, which the study tests and rejects:

> If AEV_LL measures evidence value at agent checkpoints, then it is (a) reliable under meaning-preserving
> re-rendering, (b) specific to the evidence's content, (c) stable across actors beyond its own noise, and (d)
> correlated with the executed effect of delivering the evidence.

**Preregistered hypotheses**, reported unchanged:

| ID | Hypothesis (decision rule) | Result | Verdict |
|---|---|---|---|
| H1a | ≥ 30% of items have AEV ≤ 0 | 21.7% [18.8, 24.0] | Not supported |
| H1b | Set value is non-monotone (best subset is a proper subset) | 60.8% [58.0, 68.3] | Supported (not yet tested against a noise null, C2) |
| H1c | Cross-actor ρ < 0.6 | A1–A2: 0.07; A1–A3: 0.13 | Supported |
| H2 | ρ(AEV_LL, AEV_RO) ≥ 0.3, and TOP beats BOTTOM | ρ = 0.084 [−0.13, 0.29]; TOP 40.0% vs. BOTTOM 43.3% | Not supported (bounded null) |
| H3 | Hidden-state probe beats every baseline in AUROC (Holm) | 0.594 [0.55, 0.64] vs. Maniple-style 0.576 | Not supported |

Facets (a) and (b) of the central hypothesis were tested **post hoc**; the paper must label them as such.

**Q10. What are your research questions (RQs)?**

Recommended set (the arXiv draft's framing, sharpened):

| RQ | Question | Validity facet | Evidence |
|---|---|---|---|
| RQ1 | Is the score reliable, and is it a property of the evidence's content or of the checkpoint and the card? | Reliability, content | Re-run, re-format, paraphrase, two placebos |
| **RQ2** | Does the score agree with the causal effect of delivering the same evidence, measured by branching the agent from the same checkpoint? | **Criterion validity** (the RQ the reviewer called good) | 240 branches |
| RQ3 | Is the score invariant across actors scoring identical states, and across runs? | Invariance | A1/A2/A3; pilot vs. main |
| Implication | Can a runtime selector trained on the score gate delivery better than chance? | Consequence | 9 predictors, exact offline policy values |

### Experimental validation

**Q11. How do you validate your claims using your experiments?**

Each claim has its own experiment and its own falsification condition:

| Claim | Experiment | Would be falsified if | Result |
|---|---|---|---|
| The score is format-sensitive | Re-format re-score of 1,274 items | ρ ≥ 0.8 | ρ = 0.54: claim holds |
| The score is not about content | Cross-task and length-matched placebos | Real item > placebo, with CI > 0 | Content effect −0.0092 (CI < 0) against the cross-task placebo: claim holds. Against filler, the real item is worth more (+0.0102 [0.0041, 0.0160]), so the card's family and form, not its specific content, carry the value |
| Actor-specific beyond noise | A2 and A3 on identical frozen states | Cross-actor ρ ≈ within-actor ρ | 0.13 vs. 0.54: claim holds |
| Not linked to outcomes | 240 branches, TOST | 90% CI reaches 0.3 | [−0.10, 0.26]: claim holds (bounded) |
| Cannot be exploited by a selector | Grouped CV and exact offline policy value | Probe gate > random gate of the same size | 0.039 vs. 0.038: claim holds |

**Q12. What experiments will you conduct to validate your claims?**

**Done:** everything in Q11, the pilot replication, the memorisation split, and edit-token scoring.

**Still needed**, in priority order:

| # | Experiment | Cost | Objection it answers |
|---|---|---|---|
| N2 | **Gold-location ladder.** F5-format cards with the gold file + symbol (L3), the gold file only (L2), a plausible wrong file (L1) and the placebo (L0), scored by forward passes | CPU/GPU hours | Content-blind score vs. content-poor evidence. A monotone L3 > L2 > L1 > L0 means the score sees content when it exists |
| N3 | **GOLD-HINT and WRONG-HINT branch arms** (about 120 branches) | ~1–2 GPU-days | Can the branch instrument detect a known-strong effect at all? Without this, the RQ2 null could be a blind instrument |
| C4 | **Attenuation ceiling.** Seed-split outcome reliability, then √(r_x·r_y) | CPU | Was ρ ≥ 0.3 even observable? If the ceiling is ≈ 0.3, RQ2 rules out only a strong link |
| C1 / N1 | **Variance decomposition.** Checkpoint, content, format and noise shares, with a placebo × format design | CPU + 2 scoring passes | Turns "mostly the checkpoint" from an argument into a number |
| C6 / M4 | **Observed-evidence stratum**, plus more F1–F4 items targeted at the gold-test modules | CPU, then GPU | 89% of items are model opinions |
| G1 / M3 | **More seeds and checkpoints**: 4 seeds, 60–100 checkpoints including late ones | GPU-days | Turns the bounded null into a well-powered test; covers late-trajectory evidence |
| Q3 test | **Format arms in branches** | ~1 GPU-day | Measurement artifact vs. genuine format effect |
| M2 | **Post-cutoff tasks** (SWE-rebench-V2, the preregistered dataset) | GPU-days | Contamination |

**Q13. How will you demonstrate that your proposed approach actually solves the identified research problem?**

The "approach" is the **validity protocol**: re-run, re-format, paraphrase, two placebos, cross-actor scoring
and executed branches. A protocol solves the problem only if it can return both answers: it must **accept a
valid score** and **reject an invalid one**. Today it has only ever rejected. Demonstrating it needs three
pieces:

1. **Positive control on the score (N2).**
   - If the protocol scores gold-location cards above wrong-location cards, it can see content.
   - The current "placebo scores as well" result then means the *evidence* is content-poor, not that the
     protocol is blind.
2. **Positive control on the criterion (N3).**
   - If GOLD-HINT branches raise resolution and WRONG-HINT branches lower it, the branch instrument has power.
   - The RQ2 null is then informative.
3. **Ceiling (C4).** Report the maximum correlation the design could observe, so the threshold of 0.3 is shown
   to be reachable.

With these three, the claim becomes: "the protocol discriminates valid from invalid evidence signals, and
gold-likelihood utility on real harness evidence fails it." Without them, a reviewer can say the protocol
rejects everything.

### Overall paper review

**Q14. Have you checked all these problems and whether your proposed approach addresses them?**

| Reviewer concern | Status | Action |
|---|---|---|
| Practical vs. research problem mismatch | **Valid; not yet fixed in `main.tex`** | Reframe as in Q7 |
| Novelty of gold-likelihood in agents | Addressed: new unit and question, estimator disclaimed | Position Bridge Evidence in the introduction |
| Actor-specific = failure? | **Overstated in places** | Use the Q2 wording: invariance, not failure |
| Format: measurement or performance? | **Not tested** | Say so; add format arms (Q3) |
| Genuine vs. artifact state-dependence | Partly addressed (noise floor, placebos) | Add N2 and C1 |
| "Which evidence should we provide?" | Not answered, and out of scope | Remove from the claims (Q5) |
| Validation of claims | Done for the measurement claims | Add positive controls N2 and N3, and C4 |
| RQ2 | Good, but a bounded null | Add C4 and G1 |
| Writing | Dense | Shorten (see below) |

**Writing, made more straightforward:**
- Give one sentence each for the problem, the hypothesis and the answer at the top of the introduction.
- Use one RQ per validity facet.
- Move preregistered H1a–H3 to a single table.
- Move the pilot and the deviations to the appendix.
- Use "score" or "label" consistently; do not alternate between "measure", "label", "utility" and "value".

**Q15. Overview of the paper: problem, hypothesis, RQs and experimental validation.**

| Part | Content |
|---|---|
| **Motivation** (practical problem) | Coding-agent harnesses insert evidence (test failures, tracebacks, localizations, plans), and more is not always better. To choose, the field scores evidence by how much it raises the model's likelihood of the gold fix (gold-likelihood utility), and trains selectors on that score |
| **Research problem** | Is that score a valid measure of evidence value inside a multi-turn agent trajectory? |
| **Hypothesis** | If valid, the score is reliable under re-rendering, specific to content, stable across actors beyond its noise, and correlated with executed outcomes |
| **RQ1** | Reliability and content: deterministic (ρ = 1.00) but format-sensitive (0.54). An unrelated-task placebo scores as high as the real item (ρ = 0.56). Only 5.7% of items help beyond the noise floor |
| **RQ2** | Criterion: across 240 executed branches, ρ = 0.084; the 90% CI [−0.10, 0.26] excludes 0.3. The best-ranked item resolved 40.0% of branches, the worst-ranked 43.3% |
| **RQ3** | Invariance: the agent and its own base model agree at ρ = 0.13. The harm rate differed between two harnesses (57.1% vs. 21.7%), confounded with precision and references |
| **Implication** | A hidden-state selector reaches AUROC 0.594 and gates no better than random (0.039 vs. 0.038). Delivering everything (0.046) beats both |
| **Data** | SWE-bench Lite: 291 gold-valid tasks, 291 rollouts (36.1% resolved), 573 checkpoints, 1,274 items in six families, actor SWE-Lego-Qwen3-8B, two re-scoring actors |
| **Validation design** | Preregistered thresholds, repository- or task-clustered bootstrap CIs, Holm correction, TOST for RQ2, all deviations logged |
| **Conclusion** | At agent checkpoints, gold-likelihood utility mostly measures the checkpoint and the card format, not the evidence, and should be validated against executed behaviour before being used to train selectors |
| **Contribution** | The first item- and checkpoint-level validity audit of this score in a coding agent; a reusable validity protocol (needs positive controls N2 and N3); a released testbed |

---

## 5. Weak points a reviewer will still press, with honest answers

1. **89% of the evidence is model opinion.** The conclusions describe A1's plans and localizations more than
   runtime evidence. *Answer:* report the observed stratum (C6) and add targeted F1–F4 items (M4).
2. **Early checkpoints only.** At 28 of the 30 validated checkpoints, no gold file had been edited yet.
   *Answer:* M3 samples late checkpoints.
3. **The RQ2 null is bounded and could come from low power.** 83% of resolution deltas are zero, and there are
   only 2 seeds. *Answer:* C4 (ceiling), G1 (4 seeds) and N3 (instrument sensitivity).
4. **The pilot-to-main harm difference (57.1% → 21.7%) is confounded.** Harness, precision, engine, reference
   set and checkpoints all changed between the runs. Call it "differed", not "unstable". *Answer:* C3 (gold-only
   AEV) and G2 (re-score pilot checkpoints with the main scorer).
5. **Contamination.** SWE-bench Lite predates the actors (D1). *Answer:* the memorisation split shows no
   effect; M2 runs post-cutoff tasks.
6. **Single primary actor and dataset.** *Answer:* M1 (SWE-smith) and M5 (a different actor family).
7. **Post hoc framing.** The validity-facet organisation and controls came after the main results. *Answer:*
   the preregistered verdicts are reported unchanged in their own table, and every post hoc analysis is
   labelled as such.

## 6. Minimum change set before resubmission

1. Reframe the introduction and the RQs (Q7, Q10). No new data needed.
2. Run N2 (gold-location ladder) and C4 (attenuation ceiling). These are cheap and decide the headline.
3. Run N3 (GOLD-HINT / WRONG-HINT arms). This decides whether RQ2 is informative.
4. Report C6 (observed-evidence stratum) and C1 (variance decomposition).
5. Bring the VERITAS README in line with the paper. The README describes SWE-rebench-V2 and RQ4 confirmation
   rollouts; the paper uses SWE-bench Lite and offline policy evaluation.
