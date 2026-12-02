# VERITAS: results audit, novelty assessment and journal targets (25 Nov 2026)

Builds on `reports/VERITAS novelty and publishability.md` (earlier session). This version adds
(a) an audit of the frozen main-study numbers (`runs/actor1-lite3d-nf4xml-v2/analysis/`, 125 tasks,
156 checkpoints, 364 items; the top-up is still collecting and has not changed any number), (b) a
re-check of the literature with Consensus (24 papers from 8 searches, free tier, 3 results per
search), and (c) a ranked list of journals.

## 1. Bottom line

| Question | Answer |
|---|---|
| Is it novel? | **Moderately: about 5.5 out of 10 now, about 7 out of 10 with the planned controls.** None of the methods is new. What is new is the *unit of analysis*: one piece of evidence, valued at one mid-trajectory checkpoint of a multi-turn SWE agent. The *validity test* is also new: that value is checked against branched rollouts, a second actor and runtime predictors. No paper found does this. |
| Strongest contribution | A preregistered **negative result about a widely used proxy**. The gold-likelihood utility of context does not track rollout outcomes (ρ = −0.03), does not agree across actors (ρ = −0.12), and cannot be predicted at runtime (best AUROC 0.55, nothing beats a size-matched random gate). |
| Weakest point | The headline "57% of evidence is harmful" does not hold up on its own. That figure is close to what pure noise would give (50%). It also flips under the second actor (19.5% harmful). It has to be reframed (§2.1). |
| Best journal now | **TMLR** (rolling submission; judged on correctness, not novelty; negative results welcome) or **Empirical Software Engineering (EMSE)**. |
| Best journal after the additions | **ACM TOSEM**, with **IEEE TSE** a stretch that needs post-cutoff data and a third actor. |

## 2. Results audit: what the numbers actually support

### 2.1 RQ1 harm rate: report it against a noise threshold, and per actor

The H1a threshold (≥30% of items with AEV ≤ 0) is too easy to pass. If AEV were symmetric noise
around zero, about 50% of items would count as "harmful". The observed 57.1% [51.9, 63.4] is only
modestly above that. The AEV distribution is concentrated near zero: median −0.005, IQR
[−0.037, +0.015]. Recomputed from the 354 cross-labelled items in `report.json`:

| threshold τ | harmful (AEV < −τ) | helpful (AEV > τ) | inside ±τ | harmful : helpful |
|---|---|---|---|---|
| 0 | 57.9% | 42.1% | 0% | 1.4 : 1 |
| 0.01 | 44.6% | 29.1% | 26.3% | 1.5 : 1 |
| 0.02 | 34.2% | 18.1% | 47.7% | 1.9 : 1 |
| 0.05 | 18.9% | 4.8% | 76.3% | **3.9 : 1** |

**The asymmetry grows with effect size.** Small values are split roughly evenly, but large values are
about four times as likely to be harmful as helpful. This is the most defensible form of the RQ1
finding, and it is stronger than the headline rate. It still needs a noise floor from placebo and
repeat-measurement controls before τ = 0.05 can be called "real".

**Actor dependence.** Actor 2 (Qwen2.5-Coder-14B) rates only **19.5%** of the same items as harmful,
against 57.1% for actor 1. Sign agreement between the actors is 46.3%, which is below chance.
Together with H1c (ρ = −0.12), this means "evidence is mostly harmful" is a property of **actor 1**,
the fine-tuned SWE-Lego-Qwen3-8B at NF4. It is not a property of the evidence. One plausible
mechanism that you can test: an agent fine-tuned on a fixed trajectory format is pushed
off-distribution by any inserted evidence block, while a general instruct model is not. Present
the result per actor. A paper that leads with "57% harmful" will be refuted by its own Table H1c.

### 2.2 Best set is often empty

Among the 154 checkpoints with at least 2 families, the best subset is **empty** at 56 (36%), a
proper subset at 52 (34%) and the full set at 46 (30%). In the offline policy evaluation, NONE (0.000)
beats ALL (−0.021; NONE − ALL CI [−0.001, 0.052]). "Delivering nothing is at least as good as
delivering everything" is a clean, quotable result. It agrees with SWE-Pruner [11], Squeez [12] and
SWE-ContextBench [13], which all report that unfiltered context adds little or hurts.

### 2.3 Learned gates are no better than a random gate of the same size

GATE[probe_full] = −0.009 and RANDOM_SAME_SIZE[probe_full] = −0.009, with identical CIs. Every
learned gate gets about half the gain of NONE over ALL, and gets it **only by delivering less**,
not by choosing better items. This is a sharper way to state RQ3 than "AUROC 0.55". It rules out
the reading that "the probe is weak but useful".

### 2.4 RQ3 contains two artefacts that must be fixed before submission

1. **ECE = 0.000 for every model.** This is a bug in the method, not a sign of good calibration.
   `src/veritas/probe.py:118-122` fits isotonic regression on the out-of-fold probabilities and then
   computes ECE *on the same points*. In-sample isotonic calibration drives binned ECE to almost
   zero. Either calibrate with nested CV or drop the column. A reviewer who sees a column of zeros
   will doubt everything else in the table.
2. **probe_hidden = probe_full = probe_no_state to three decimals** (0.554 / 0.553 / 0.553; Holm
   p = 1.000; difference CI ±0.002). The item and state features contribute nothing next to the
   hidden-state vector. That is a finding, but confirm it is not a feature-assembly bug, for
   example the non-hidden columns being dropped or overwhelmed by unscaled hidden-state dimensions.
   Add a one-line check to the paper.

Also: the probe has p_null = 0.041 against random scoring, but its 95% CI [0.473, 0.640] includes
0.5. The probe-vs-baseline tests are all INCONCLUSIVE, not "probe = chance". Say "no usable
prediction", not "unpredictable".

### 2.5 RQ2 (rollout validity) is a bounded null, not a clean null

87% of the ΔResolved values are exactly 0. Resolution happens in 6–10 of 60 branches per arm, and
30–39 of 60 branches per arm stop at the credit cap. The CI [−0.17, 0.15] does rule out ρ ≥ 0.3,
so that much is a valid preregistered rejection. Anything smaller than that cannot be ruled out.
The secondary F2P-fraction outcome (ρ = −0.09 [−0.28, 0.11]) is the continuous outcome reviewers
will want. It points the same way, which helps.

### 2.6 Test-output result (0/14 vs 6/19, Fisher p = 0.027)

This is exploratory and will not survive Holm correction across the family contrasts. New outside
evidence supports it, though. ExecCritic [6] reports that tests written by the agent itself
**lowered** the resolve rate on SWE-bench Verified from 61.2% to 57.3%, and only tests from a
stronger model helped. That gives the paper a published mechanism: self-generated tests encode the
agent's own wrong behavioural target. The contrasting evidence is that oracle or industrial test
feedback helps [16][2]. The reconciliation is "agent-produced test output vs. oracle or
human-designed tests", and the paper needs to state it.

### 2.7 What holds up

Preregistered thresholds, a deviation log (D1–D12), a pilot-to-main replication check (RQ3
regressed to the mean; RQ1 replicated), Holm correction, task-clustered bootstrap, leave-one-repo-out
sensitivity, a memorization split (harm rate in the low-memorization half: 64.6%, so contamination
does not explain RQ1 away), and a hash-chained ledger. These are better than typical for LLM-for-SE
papers, and they are the paper's best defence.

## 3. Novelty, claim by claim (literature re-checked with Consensus)

Scale: 0 = already published, 10 = no precedent.

| # | Claim | Score | Closest prior work | What is still new |
|---|---|---|---|---|
| C1 | Per-item, per-checkpoint counterfactual evidence value (AEV_LL, exhaustive 2^\|G\| + Shapley) | **4** | MANIPLE fact selection, single-turn [3]; gold-likelihood retrieval reward, RLCoder [7]; exact Shapley over RAG documents [8]; bug-report ablations on SWE-bench Pro, task-level [1] | Unit: evidence item × mid-trajectory agent checkpoint. The estimator is CXMI and must be presented as borrowed. |
| C2 | Likelihood utility vs. executed branched rollouts | **7** | Forking and branching is established: CRR [9], CAR [10]. Proxy failure in agents: retrieval recall in τ-bench [4] | First correlation between gold-likelihood context utility and *agent rollout* outcomes. [4] is the closest and newest neighbour (different proxy, different domain); cite it as concurrent. |
| C3 | Cross-actor agreement on identical frozen checkpoints | **6** | LLM-Specific Utility, CIKM 2026: utility is model-specific in QA [5] | First measurement inside coding-agent states; also the harm-rate inversion (57% vs 19.5%) |
| C4 | Runtime harm prediction (probes vs. 9 baselines, Holm) | **5** | Internals predict correctness and context efficacy in QA [14]; latent conflict probes [15] | Target is item-level *signed harm* inside agents; the learned-gate = random-same-size result |
| C5 | Bug-discriminating test output never raised gold likelihood | **6, fragile** | Tests help: [16], [2]; self-written tests hurt: ExecCritic [6] | Item-level, inside the trajectory; exploratory after Holm |
| RQ1 | More evidence is not better; best set is often a proper subset or empty | **3** | MANIPLE [3]; SWE-Pruner [11]; SWE-ContextBench [13]; Khatib et al. [1] | The interaction (non-additivity) test, and asymmetry that grows with effect size |

**Overall: about 5.5 out of 10.** The individual pieces are known, and the combination is not.
The paper is novel as a **measurement-validity study**: it takes a proxy that the
retrieval-for-code community trains on (RLCoder [7] and its successors), tests it in the agentic
setting, and shows it fails. It is not novel as a method paper. The planned additions (reliability
ceiling, placebos, edit-token AEV, post-cutoff subset, same-family second actor) would raise it to
about 7. They would let the paper say *why* the proxy fails, which no neighbouring paper does.

**Pre-emption watch.** Khatib et al. 2026 [1] (controlled information ablations with agents on
SWE-bench Pro, 2 models) and Ding et al. 2026 [4] (proxy-metric failure in tool-use agents) are the
two newest papers closest to this one. Neither works at the checkpoint or item level, and neither
uses gold likelihood. Both have to be in the related work, framed as complementary. Also note: the
Consensus metadata labels MANIPLE and RLCoder as "ICSE-Companion"; check the proceedings before
citing them.

## 4. Journal targets (ranked)

Venue facts below come from general knowledge as of mid-2026 and were not re-fetched. Impact factors
and turnaround times are approximate. Check each journal's current author guidelines before submitting.

| Rank | Journal | Fit | Bar vs. current state | What it needs from you | Typical turnaround |
|---|---|---|---|---|---|
| 1 | **Transactions on Machine Learning Research (TMLR)** | Very high. It reviews for correctness and evidence, explicitly not for significance or novelty, so a rigorous negative result fits it well. The probing/RAG framing suits its audience. | **Submittable after the §2.4 fixes.** | Reframe as "Does gold-likelihood context utility measure anything for coding agents?"; release the code and corpus; fix ECE | ~2–4 months, rolling |
| 2 | **Empirical Software Engineering (EMSE, Springer)** | Very high. Empirical SE, LLM agents, accepts negative and replication results; preregistration and a deviation log are valued. | Close: needs §2.1 reframing, reliability ceiling, placebo | Items 1–3 and 5 of the checklist in §5; replication package (Zenodo DOI) | ~4–8 months |
| 3 | **ACM TOSEM** | High. Q1, strong LLM4SE presence; also has a replications/negative-results paper category (check the current CFP). | Needs most of the additions | Checklist items 1–7; the stronger the "why it fails" story, the better | ~4–9 months |
| 4 | **Journal of Systems and Software (JSS)** / **Information and Software Technology (IST)** | Medium-high. Q1 empirical SE, more accepting of a scoped study. | Reachable with the reframing plus the reliability ceiling | Checklist items 1–3 | ~3–6 months |
| 5 | **Automated Software Engineering (Springer journal)** | Medium. LLM agents are on topic; lower bar. | Reachable now | Reframing and fixes | ~3–6 months |
| 6 (stretch) | **IEEE TSE** | High prestige. Reviewers will demand generality. | Far: single actor, single benchmark, pre-cutoff | Post-cutoff replication (SWE-bench-Live or SWE-rebench), a third actor, more seeds | ~6–12 months |

**Fast options to set priority, run in parallel with a journal submission:**
- **arXiv preprint now.** This area moved fast in 2026 ([1], [4], [9], [10] are all 2026), so a
  public timestamp matters.
- **Negative-results workshops:** "I Can't Believe It's Not Better" (ICBINB; NeurIPS and ICLR
  editions) and the Insights from Negative Results in NLP workshop (ACL venues). Both are
  non-archival or short, so a later journal version is usually still allowed. Check each workshop's
  policy.
- **Conference alternatives** if you prefer them over a journal: ESEM (empirical SE, accepts negative
  results), SANER RENE (next cycle ~autumn 2027) and ICSME. The ICSE 2027 and MSR 2027 registered-
  report deadlines have passed.

**Recommendation.** Post on arXiv immediately after the §2.4 fixes. Then choose between:
- **TMLR first**, if you will not run more experiments. It is the venue that most values exactly
  what you have: rigour plus a clear negative result.
- **EMSE first, then TOSEM**, if you will spend 2–4 weeks on the reliability ceiling, placebos and
  edit-token AEV. Those three turn the paper from "a proxy failed" into "here is why it fails",
  which is what TOSEM reviewers reward.

## 5. Pre-submission checklist (priority order)

1. **Fix ECE** (nested-CV calibration or drop the column) and verify the probe feature sets (§2.4). *Hours.*
2. **Reframe RQ1** per actor and per threshold; lead with the asymmetry that grows with effect size (§2.1). *Analysis only.*
3. **Within-actor reliability ceiling**: re-score a subset with permuted evidence order or paraphrased items and report split-half ρ. This decides whether H1c means "model-specific" or "noisy". *Most important new experiment; ~1 GPU-day.*
4. **Placebo items** (length-matched irrelevant text; same family from a different task) to set the noise floor τ*.
5. **Edit-token-only AEV**, to answer the averaging-dilution critique. If agreement with rollouts recovers, that is a positive finding.
6. **Finish the top-up** (~245 tasks) and report main and extended results side by side, as `STUDY_3DAY.md` §9 already commits to.
7. Post-cutoff subset plus a same-family second actor (needed for TOSEM/TSE; optional for TMLR/EMSE).
8. Related work: add [1], [4], [5], [6], [13], [14] from this check to the earlier must-cite list, and open every citation before submitting.

## References (found and checked through Consensus)

1. [What Makes a Good Bug Report for an AI Agent?](https://consensus.app/papers/details/w:7f4000dc-ae27-45c3-94bc-47f096b6e026/?utm_source=claude_code) — Khatib et al., 2026, arXiv
2. [When Does Context Help? A Controlled Study of LLM-Based Bug Fixing](https://consensus.app/papers/details/w:f1ec3b5b-92f0-4c7a-b6d4-285c6be0fd58/?utm_source=claude_code) — Gummadavelli et al., 2026, EAI Endorsed Trans. IoT
3. [The Fact Selection Problem in LLM-Based Program Repair](https://consensus.app/papers/details/w:08ddb5d4-e8e6-41bb-b344-c535f4d986b5/?utm_source=claude_code) — Parasaram et al., 2025, ICSE
4. [When Retrieval Metrics Mislead: Measuring Policy Signal in Long-Horizon Tool-Use Agents](https://consensus.app/papers/details/w:11653985-1750-492f-9b4f-22336729ce7d/?utm_source=claude_code) — Ding et al., 2026, arXiv
5. [LLM-Specific Utility for Retrieval-Augmented Generation](https://consensus.app/papers/details/w:4419586e-fda7-4102-a8b4-09a057da83e2/?utm_source=claude_code) — Zhang et al., 2026, CIKM
6. [ExecCritic: Learn to Test, Test to Improve for Coding Agents](https://consensus.app/papers/details/w:fc979fef-47f5-4b22-bfed-58fcebdd2b89/?utm_source=claude_code) — Tao et al., 2026, arXiv
7. [RLCoder: Reinforcement Learning for Repository-Level Code Completion](https://consensus.app/papers/details/w:7f095835-ea67-477c-a7f1-62ee0bdc522e/?utm_source=claude_code) — Wang et al., 2025, ICSE
8. [Source Attribution in Retrieval-Augmented Generation](https://consensus.app/papers/details/w:176845c3-7ba9-4cc4-848f-2c14253d01af/?utm_source=claude_code) — Nematov et al., 2026, CCIS
9. [Counterfactual Rollout Replay: Forkable Environments as Free Process Rewards for SWE Agents](https://consensus.app/papers/details/w:c994dd45-7281-423f-b899-6eeb91a3ddd3/?utm_source=claude_code) — Li et al., 2026, arXiv
10. [Causal Agent Replay: Counterfactual Attribution for LLM-Agent Failures](https://consensus.app/papers/details/w:1bc36161-b389-4cab-981e-0fa4c267c438/?utm_source=claude_code) — Shah, 2026, arXiv
11. [SWE-Pruner: Self-Adaptive Context Pruning for Coding Agents](https://consensus.app/papers/details/w:c7353d05-f5e6-4347-9602-ece29595aafe/?utm_source=claude_code) — Wang et al., 2026, arXiv
12. [Squeez: Task-Conditioned Tool-Output Pruning for Coding Agents](https://consensus.app/papers/details/w:338ea68d-c7fd-4928-8647-c27795cf4006/?utm_source=claude_code) — Kovács, 2026, arXiv
13. [SWE Context Bench: A Benchmark for Context Learning in Coding](https://consensus.app/papers/details/w:b3403fdf-e8cf-4fda-b7fc-36dced4dd3c6/?utm_source=claude_code) — Zhu et al., 2026, arXiv
14. [LLM Microscope: What Model Internals Reveal About Answer Correctness and Context Utilization](https://consensus.app/papers/details/w:81e67cc6-618d-4f25-bb79-0ce0b5141c64/?utm_source=claude_code) — Liu et al., 2025, arXiv
15. [Beyond Black-Box Interventions: Latent Probing for Faithful RAG (ProbeRAG)](https://consensus.app/papers/details/w:a96aab51-9256-4742-860c-7c9f4a5f8b22/?utm_source=claude_code) — Gao et al., 2026, Findings of ACL
16. [Agentic Program Repair From Test Failures at Scale](https://consensus.app/papers/details/w:7d7f77f3-041d-4cc3-8b63-85cf71cb74b6/?utm_source=claude_code) — Maddila et al., 2026, IEEE TSE
