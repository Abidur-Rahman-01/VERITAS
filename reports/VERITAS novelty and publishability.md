# VERITAS earns novelty through setting, not method

VERITAS is **partly novel and publishable, but not yet as a main-track paper**. None of its building blocks is new. AEV_LL is pointwise CXMI (conditional cross-mutual information) applied to a gold edit. Gold-likelihood context utility has been a standard retrieval label since 2022, and it has already reached repository-level code. Exact Shapley over context sources has been done for RAG. Branching rollouts from restored agent checkpoints became a crowded technique in 2026. The combination appears to be new. Across roughly 15 searches per strand, the research notes found no paper that values individual evidence items counterfactually at intermediate checkpoints of a multi-turn repair agent, tests that likelihood value against executed branches, compares it across two actors on identical frozen states, and runs five families of harm predictors against it with multiplicity correction. That absence is a search result, not proof. The strongest contribution is therefore a **negative, proxy-validity result**: a widely used gold-likelihood utility signal does not track rollout outcomes (Spearman -0.03), does not agree across actors (rho -0.12), and cannot be predicted at runtime (all baselines at chance). Most RQ1 phenomena repeat what MANIPLE (an ICSE 2025 fact-selection study) and the RAG noise literature found, in a new setting: more evidence is not better, many items hurt, and the best set is a proper subset. The test-output result (0/14) is contrarian and fragile. As it stands, the study fits a negative-results track, a workshop or an arXiv preprint. Reviewers will flag a single seed, a single quantized 8B actor, a pre-cutoff benchmark and a floor-effect validation null. With the planned placebo, reliability-ceiling, edit-token and post-cutoff additions, it becomes a credible empirical-SE journal paper (EMSE or TOSEM) and a plausible main-track submission.

**How to read the sourcing.** The underlying notes grade their sources, and this report keeps the grades. Unmarked citations were checked against the primary source (an arXiv abstract or HTML page, ACL Anthology, PMLR or an official CFP). **(snippet)** marks a claim the notes saw only in a search-engine snippet or summary, or as a citation inside another paper. **(background)** marks a claim from the note-writers' prior knowledge that was not re-fetched. Treat both flags as "open the paper before citing a number".

## Each claim has precedent; the combination does not

The table gives the verdicts. The paragraphs after it explain them claim by claim.

| Claim | Verdict | Closest prior art | What remains new |
|---|---|---|---|
| (1) Per-item, per-checkpoint AEV_LL with exhaustive 2^\|G\| subsets and Shapley | **Partly novel** (estimator and method already done; setting new) | CXMI/P-CXMI, FILCO, EPR, REPLUG, Atlas-LOOP, RECOMP, RLCoder; exact Shapley over RAG docs (Nematov et al.); MANIPLE | Unit of analysis (evidence item at a mid-trajectory agent checkpoint); gold-*edit* value function; families produced by other models |
| (2) Likelihood estimator vs branched rollouts: no agreement | **Novel question, weak evidence**. Branching itself is already done. | CRR, SWE-Replay, RippleCP; ContextCite's LDS; LongPPL, FILCO, eRAG proxy-failure results | No paper found that reports a correlation between gold-likelihood context utility and *agent* rollout outcomes |
| (3) Cross-actor item-value agreement on identical checkpoints | **Partly novel** | Zhang et al. "LLM-Specific Utility" (QA); CodeFilter (claims cross-model transfer) | First such comparison found inside coding-agent states; uninterpretable without a within-actor reliability ceiling |
| (4) Runtime harm prediction at chance across probes and four baseline families | **Partly novel** | Probing-RAG, SeaKR, CtrlA, ProbeRAG, Repoformer; Moskvoretskii et al. (gating near chance); Silva et al. (coding-agent probes work for outcomes) | Item-level *signed harm* target in agents; head-to-head with Holm correction |
| (5) Bug-discriminating test output never raised gold likelihood | **Novel but contrarian and fragile** | MANIPLE, ORACLE-SWE (tests help); "To Run or Not to Run", BSG-VA (weak/none) | No controlled in-agent "with vs without failing-test output" harm measurement found |
| RQ1 (57% AEV≤0; asymmetric harm; proper-subset optimum; non-additivity) | **Mostly already done** (phenomenon); **partly novel** (interaction test, in-agent setting) | MANIPLE; Complexity Trap; SWE-Pruner; CodeFilter; Power of Noise; Lost in the Middle | Explicit non-additivity at agent checkpoints; harmful/helpful asymmetry at a stated threshold |

### Claim 1: the estimator is CXMI, the subset game is standard, the setting is new

In form, AEV_LL is a **per-instance CXMI**. Fernandes et al. defined CXMI as the gap in the same model's cross-entropy on *reference* outputs with and without context ([ar5iv](https://ar5iv.labs.arxiv.org/html/2105.03482)). The pointwise version, P-CXMI, appears in their ACL 2023 follow-up (background) ([arXiv](https://arxiv.org/abs/2109.07446)). FILCO had already used CXMI as a gold-output probability ratio to select context spans for RAG ([arXiv](https://arxiv.org/html/2311.08377)). The general practice of labelling context by gold-output likelihood runs through EPR, REPLUG's LM-supervised retrieval, Atlas's perplexity distillation and its leave-one-out variant LOOP, and RECOMP (all background) ([EPR](https://arxiv.org/abs/2112.08633); [REPLUG](https://arxiv.org/abs/2301.12652); [Atlas](https://arxiv.org/abs/2208.03299); [RECOMP](https://arxiv.org/abs/2310.04408)). It has reached repository-level code: **RLCoder (ICSE 2025) rewards retrieved candidates by how much they lower the perplexity of the target code** ([arXiv](https://arxiv.org/abs/2407.19487)). Pointwise V-information is the theoretical parent (background) ([arXiv](https://arxiv.org/abs/2110.08420)).

Exhaustive subsets with Shapley are not new as a method either. Nematov et al. computed **exact Shapley values over retrieved RAG documents** and compared them with LOO, KernelSHAP and ContextCite ([arXiv](https://arxiv.org/abs/2507.04480)). Their findings that Shapley axioms are often violated and that position bias exists come from the snippet tier. ContextCite attributes generations to context through ablation ([arXiv](https://arxiv.org/abs/2409.00729)). AgentSHAP applies Shapley to agent tools (snippet) ([arXiv](https://arxiv.org/abs/2512.12597v1)).

What none of these does, as far as the notes found, is value **individual evidence items at an intermediate checkpoint of a multi-turn SWE agent**. The nearest works differ in unit or outcome:

- **MANIPLE** is single-turn, function-level and runs on BugsInPy ([arXiv](https://arxiv.org/html/2404.05520v3)).
- **ORACLE-SWE** adds or removes signal *types* per task, not per item and checkpoint ([arXiv](https://arxiv.org/abs/2604.07789)).
- **SCAE** attributes agent *steps*, not evidence, and its outcome is gold-file recall rather than repair ([arXiv](https://arxiv.org/abs/2608.22960)).

Claim 1 is therefore new in its *setting and unit of analysis*. Present the estimator as borrowed. Claiming it as a contribution would be rejected.

### Claim 2: the validation question is new, but the null looks like a floor effect

Branching from restored agent and sandbox state is established 2026 practice:

- **CRR**, accepted at NeurIPS 2026, forks environments at decision points for RL credit assignment ([arXiv](https://arxiv.org/abs/2609.33875)).
- **SWE-Replay** branches from archived trajectories for test-time scaling (abstract seen via search listing) ([arXiv](https://arxiv.org/abs/2601.22129)).
- **RippleCP** measures counterfactual checkpoint value with 106 branches on 12 SWE-bench Verified tasks ([arXiv HTML](https://arxiv.org/html/2610.09088)).

VERITAS cannot claim the branching machinery. It can claim the *question*. ContextCite's Linear Datamodeling Score checks attributions against the same quantity, log-probability under ablation, not against task success ([arXiv HTML](https://arxiv.org/html/2409.00729)). The related proxy-failure results are all one step removed from agents:

- Standard perplexity shows "almost no correlation" with long-context task scores (LongPPL, ICLR 2025) ([arXiv](https://arxiv.org/abs/2410.23771)).
- CXMI-selected context loses to string heuristics on several FILCO tasks ([arXiv](https://arxiv.org/html/2311.08377)).
- Answer-likelihood features correlate only weakly with answer quality in RAG, Spearman about 0.25 to 0.30 (snippet) ([arXiv](https://arxiv.org/pdf/2601.14546)).

**No paper found reports a rank correlation between gold-likelihood context utility and agent rollout outcomes**, so -0.03 is a new data point.

The weakness is evidential. **87% zero deltas, with many branches stopped by the budget cap, is the signature of a binary-outcome floor.** Most branches from checkpoints that were already failing fail under every arm. The SANER RENE track explicitly treats nulls caused by "a lack of statistical power" as weak ([SANER 2027 RENE](https://conf.researchr.org/track/saner-2027/saner-2027-reproducibility-studies-and-negative-results-rene-track)). On the defensive side, the CI [-0.17, 0.14] already rules out even moderate agreement. That supports a *bounded-null* framing, but only if heavy ties are handled honestly. Report the statistic on the non-zero subset as well, and add a continuous outcome, such as test-pass fraction or RippleCP-style recovery cost.

### Claim 3: model-specific utility is known in QA, but untested in agent states

Zhang et al. showed in QA that **"each LLM performs best with its own utilitarian evidence"**, and that same-family models transfer better than cross-family ones ([arXiv HTML](https://arxiv.org/html/2510.11358v2)). The notes disagree on its venue: one lists it as arXiv only, the other as CIKM 2026. Check before citing. In code, CodeFilter labels cross-file chunks by likelihood impact and claims its filter "generalizes across different models" ([arXiv](https://arxiv.org/abs/2508.05970)). That is a tension VERITAS must discuss, not ignore. No study was found that measures cross-model rank agreement of per-item value on identical coding-agent checkpoints. Here VERITAS's result (rho -0.12, CI [-0.25, 0.01], 354 items) is new.

The CI excludes positive agreement, which is a strong statement. It cannot yet be read as model-specificity. The two actors differ in generation, size and fine-tuning (Qwen3 vs Qwen2.5, 8B vs 14B). Without a within-actor split-half or paraphrase reliability ceiling, "values are model-specific" is indistinguishable from "per-item AEV_LL is mostly noise". That is exactly why the planned robustness ceiling is the single most important addition.

### Claim 4: hidden-state gating works for "does the model know", not for "will this item hurt"

Hidden-state gating of retrieval is well established:

- **Probing-RAG** (Findings of NAACL 2025) trains a prober on intermediate hidden states ([arXiv](https://arxiv.org/abs/2410.13339)).
- **SeaKR** (ACL 2025) re-ranks snippets by how much each reduces internal-state uncertainty, the closest item-level analogue ([ACL Anthology](https://aclanthology.org/2025.acl-long.1312)).
- **CtrlA** and **ProbeRAG** probe confidence and knowledge conflict ([CtrlA](https://arxiv.org/abs/2405.18727); [ProbeRAG](https://arxiv.org/abs/2510.12460)).
- **Repoformer** (ICML 2024 oral) self-assesses whether retrieval will help code completion, using with/without-retrieval labels ([PMLR](https://proceedings.mlr.press/v235/wu24a.html)).

All of these predict *query-level* retrieval need, not item-level signed harm mid-trajectory.

The independent evidence favours VERITAS's null. **Moskvoretskii et al. (ACL 2025) benchmarked 35 methods and found several adaptive-retrieval gates near chance**: DRAGIN at ROC-AUC 0.49 on MuSiQue and RowenCL at 0.44 on NQ. Cheap uncertainty baselines matched purpose-built methods ([arXiv HTML](https://arxiv.org/html/2501.12835v2)). Orgad et al. showed that hidden-state error detectors fail to transfer across datasets ([arXiv](https://arxiv.org/abs/2410.02707)). SCAE found that trace judges measure semantic relevance rather than causal contribution, which supports the self-judge failure ([arXiv](https://arxiv.org/abs/2608.22960)).

The most useful contrast is **Silva, Tu and Monperrus (July 2026)**. Their probes on mini-swe-agent hidden states decode whether code parses, passes tests or regresses, at AUC up to 0.83, and transfer across benchmarks ([arXiv](https://arxiv.org/abs/2607.05188)). That suggests probe capacity is not the bottleneck: the internals encode *own-outcome* correctness but not *counterfactual evidence harm*.

Two cautions apply:

- **The probe CI [0.47, 0.64] includes the roughly 0.6 skill typical of QA gating.** The claim must be "no evidence of usable item-level harm prediction at this scale", not "unpredictable".
- **MANIPLE's learned selector fixed 88/157 test bugs using about 19K prompts** ([arXiv](https://arxiv.org/html/2404.05520v3)). A "MANIPLE-style" model trained on a few hundred items is not a fair replication, and reviewers will say so. AgentStop was built to *stop agents early*, not to value evidence ([arXiv](https://arxiv.org/abs/2605.15206)). Keep the "-style" suffix throughout.

### Claim 5: the test-output result contradicts most prior work and is the most fragile claim

"Bug-discriminating test output never raised gold likelihood (0/14 vs 6/19, Fisher p=0.027)" cuts against the prevailing evidence:

- In MANIPLE, error message and stack trace was the highest-gain fact for both models ([arXiv](https://arxiv.org/html/2404.05520v3)).
- ORACLE-SWE ranks reproduction tests first among oracle signals (ranking from an HTML snippet) ([arXiv](https://arxiv.org/html/2604.07789v1)).
- arXiv:2506.03283 reports that failing-test information boosted repair for all models (snippet) ([arXiv](https://arxiv.org/pdf/2506.03283v2)).

Other work aligns with VERITAS:

- **"To Run or Not to Run" (ISSTA 2026)** found that prohibiting execution cost a non-significant 1.25 pp in strong agents ([arXiv](https://arxiv.org/abs/2606.26978)).
- **BSG-VA** found that bug-contrast feedback improves evidence adequacy only modestly, with the benefit replicating in a single frontier model ([arXiv](https://arxiv.org/abs/2607.28871)).
- Test-overfitting work gives a mechanism by which tests mislead ([arXiv](https://arxiv.org/html/2511.16858v2)).

The result is genuinely new, but it rests on 33 items. **If it is one of about six family-level contrasts, Holm correction would multiply the smallest p by 6 (giving about 0.16), so it would not survive.** It also sits near the roughly 9% per-instance outcome-flip noise floor reported for temperature-0 API runs ([arXiv](https://arxiv.org/abs/2607.09691)). Present it as exploratory. Reconcile it explicitly through the oracle-vs-agent-generated distinction: ORACLE-SWE's tests are gold-derived, while VERITAS's are produced inside the trajectory. The gold-likelihood-vs-resolve distinction offers a second reconciliation.

### RQ1: the phenomenon is known; the interaction analysis is the new part

MANIPLE already showed, single-turn, that:

- no universal fact set exists;
- success is non-monotonic in the number of facts;
- some facts have negative aggregate gain (for GPT-3.5, used-method signatures at -0.12);
- the all-facts prompt fixed 12 fewer bugs than the best subset ([arXiv](https://arxiv.org/html/2404.05520v3)).

Context-management work shows that removing observations costs nothing or helps. Observation masking matches LLM summarization at about half the cost ([arXiv](https://arxiv.org/abs/2508.21433)). SWE-Pruner cuts 23-54% of tokens while improving success ([arXiv](https://arxiv.org/abs/2601.16746)). CodeFilter finds only a small share of retrieved chunks help ([arXiv](https://arxiv.org/abs/2508.05970)). Relevant-looking distractors hurt most (background) ([arXiv](https://arxiv.org/abs/2401.14887)). "57% of items AEV≤0" and "best set is a proper subset at 52/154 checkpoints (34%)" therefore restate known phenomena in a new unit.

**MANIPLE ran no interaction analysis.** That leaves VERITAS's 19 checkpoints where family singles share a sign but the optimum is still a proper subset, and the 24/52 that violate the additive prediction, as the genuinely new RQ1 content. The 33.8% vs 18.1% harmful-to-helpful asymmetry at delta 0.02 is also new. Both need a noise threshold, which the placebo and paraphrase controls would supply: non-additivity smaller than the estimator's own repeat-measurement jitter is not interaction.

## The defensible novelty statement is about measurement validity

The strongest statement the evidence supports is this:

> *To our knowledge, this is the first study to value individual evidence items counterfactually at intermediate checkpoints of multi-turn repository-repair agents. It uses a CXMI-style gold-edit likelihood with exhaustive subset and Shapley decomposition over evidence families. It then tests that widely used likelihood utility three ways: against executed branched rollouts from the same checkpoints, across two actors on identical frozen states, and against five families of runtime harm predictors under preregistered thresholds and Holm correction. It fails all three tests.*

Three claims must stay out of the paper: that AEV_LL is a new metric (it is pointwise CXMI); that exhaustive Shapley over context is a new method (Nematov et al.; Atlas-LOOP for leave-one-out); and that checkpoint branching is a contribution (CRR, SWE-Replay, RippleCP). The paper's value is converting a proxy that the RAG and code-retrieval community trains on routinely into a tested, and failed, measurement in the agentic setting. That is a cautionary methods contribution with direct consequences for anyone using gold-likelihood labels to train context selectors for agents. RLCoder and AlignCoder are the obvious downstream audience (AlignCoder is from the snippet tier) ([RLCoder](https://arxiv.org/abs/2407.19487); [AlignCoder](https://arxiv.org/html/2601.19697v1)).

One framing risk deserves attention. A triple negative invites the reading "the estimator is noise, so nothing else means anything". If AEV_LL agrees with neither rollouts nor a second actor, RQ1's percentages describe a quantity of uncertain meaning. The paper must therefore establish *within-actor reliability* first. If AEV_LL is stable under order and paraphrase within one actor, the cross-actor and rollout disagreements become substantive findings about model-specificity and about the gap between likelihood and behaviour. If it is not stable, the paper becomes a pure measurement-failure paper. That is still publishable, at a different venue with a different title.

## Reviewers will demand about thirty citations, eight of them non-negotiable

**Must-cite** (verified unless flagged):

| Area | Citation |
|---|---|
| Fact selection precursor | Parasaram et al., "The Fact Selection Problem in LLM-Based Program Repair," ICSE 2025 ([arXiv](https://arxiv.org/abs/2404.05520v2)). Co-author list partly unverified. |
| Estimator lineage | Fernandes et al., CXMI, ACL 2021 ([arXiv](https://arxiv.org/abs/2105.03482)); P-CXMI, ACL 2023 (background) ([arXiv](https://arxiv.org/abs/2109.07446)); Bugliarello et al., XMI, ACL 2020 (cited via Fernandes); PVI, ICML 2022 (background) ([arXiv](https://arxiv.org/abs/2110.08420)) |
| Gold-likelihood utility labels | FILCO ([arXiv](https://arxiv.org/html/2311.08377)); REPLUG, EPR, Atlas PD/LOOP, RECOMP (all background; links above); RLCoder, ICSE 2025 ([arXiv](https://arxiv.org/abs/2407.19487)) |
| Context attribution / Shapley | ContextCite ([arXiv](https://arxiv.org/abs/2409.00729)); Nematov et al. exact Shapley for RAG ([arXiv](https://arxiv.org/abs/2507.04480)); Data Shapley and SHAP (background) ([Data Shapley](https://arxiv.org/abs/1904.02868)) |
| Proxy failure | LongPPL, ICLR 2025 ([arXiv](https://arxiv.org/abs/2410.23771)); eRAG, SIGIR 2024 (snippet/background) ([PDF](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=1494)) |
| Checkpoint branching | CRR, NeurIPS 2026 ([arXiv](https://arxiv.org/abs/2609.33875)); RippleCP ([arXiv HTML](https://arxiv.org/html/2610.09088)); SWE-Replay (search listing) ([arXiv](https://arxiv.org/abs/2601.22129)) |
| Gating and probes | Probing-RAG ([arXiv](https://arxiv.org/abs/2410.13339)); SeaKR ([ACL](https://aclanthology.org/2025.acl-long.1312)); Moskvoretskii et al. ([arXiv HTML](https://arxiv.org/html/2501.12835v2)); Repoformer ([PMLR](https://proceedings.mlr.press/v235/wu24a.html)); Silva et al. Latent Programming Horizons ([arXiv](https://arxiv.org/abs/2607.05188)) |
| Model-specific utility | Zhang et al., LLM-Specific Utility ([arXiv HTML](https://arxiv.org/html/2510.11358v2)); CodeFilter ([arXiv](https://arxiv.org/abs/2508.05970)) |
| Baseline sources and test evidence | SHERLOC, EMNLP 2026 ([arXiv](https://arxiv.org/abs/2606.24820)); AgentStop ([arXiv](https://arxiv.org/abs/2605.15206)); BSG-VA, preprint ([arXiv](https://arxiv.org/abs/2607.28871)); ORACLE-SWE ([arXiv](https://arxiv.org/abs/2604.07789)); "To Run or Not to Run," ISSTA 2026 ([arXiv](https://arxiv.org/abs/2606.26978)) |
| Contamination | SWE-bench-Live ([arXiv](https://arxiv.org/abs/2505.23419)); SWE-rebench ([arXiv](https://arxiv.org/abs/2505.20411)); SWE-Bench Illusion ([arXiv](https://arxiv.org/abs/2506.12286v4)) |

**Should-cite.** Gating and probing: CtrlA, ProbeRAG, Self-RAG, FLARE, DRAGIN, Adaptive-RAG (the last four background), Orgad et al., Semantic Entropy Probes ([arXiv](https://arxiv.org/abs/2406.15927)), and Zhang et al. "Are LLMs Good at Utility Judgments?" ([arXiv](https://arxiv.org/pdf/2403.19216)). Context management: Complexity Trap, SWE-Pruner and SWE-Pruner Pro, SCAE, and Sam-Bodden's context-needs and noise-floor paper. Robustness and test effects: Ahmed et al. on test overfitting, Lost in the Middle and Shi et al. on distraction (background), and Power of Noise (background). Background agents and metrics: SWE-agent, OpenHands and Agentless (background); AgentSHAP (snippet); Schaeffer et al. on continuous vs discrete metrics; Ranzato et al. on exposure bias (background). Reporting standards: the Baltes/Wagner LLM-in-SE empirical guidelines ([arXiv HTML](https://arxiv.org/html/2508.15503v5)) and Ouyang et al. on non-determinism ([arXiv](https://arxiv.org/abs/2308.02828v1)).

**Watch-list.** These 2026 items were seen only by title or snippet and need reading before the related-work section is final, because one of them could pre-empt part of claim 2:

- "Attributing Agent Failures to Their History Needs an Executed Counterfactual: Toward a Reporting Standard" (NeurIPS 2026 poster) ([link](https://neurips.cc/virtual/2026/168999));
- Causal Agent Replay ([arXiv](https://arxiv.org/pdf/2606.08275));
- the CAR Shapley-over-events method mentioned in a cost-utility survey ([arXiv](https://arxiv.org/pdf/2608.26195));
- COTA ([arXiv](https://arxiv.org/html/2608.21027v1));
- SWE-INTERVENE ([arXiv](https://arxiv.org/pdf/2609.39957)).

ICSE 2027 desk-rejects papers with hallucinated references ([ICSE 2027](https://conf.researchr.org/track/icse-2027/icse-2027-research-track)), so every background-tier entry must be opened.

## Current results fit a negative-results track; the additions open journal and main-track doors

### (a) The current study

The rigour signals are real and map directly onto reviewer criteria: preregistered thresholds, a deviation log, Holm correction, clustered bootstrap and a memorization split. They support ICSE's "Verifiability & Transparency" criterion and RENE's "methodological rigor" ([ICSE 2027](https://conf.researchr.org/track/icse-2027/icse-2027-research-track); [RENE](https://conf.researchr.org/track/saner-2027/saner-2027-reproducibility-studies-and-negative-results-rene-track)). Four predictable objections stand against them.

**Single seed and single 4-bit (NF4) 8B actor.** The empirical guidelines expect quantization disclosure and handling of non-determinism ([arXiv HTML](https://arxiv.org/html/2508.15503v5)). Only 21% of surveyed LLM code-generation papers addressed non-determinism, and that number is now used against single-run studies ([arXiv](https://arxiv.org/abs/2308.02828v1)).

**Pre-cutoff benchmark.** SWE-bench Lite consists of 2023 issues. SWE-Bench Illusion found file-path identification from the issue alone reaching 76% on Verified, against 53% on outside repositories ([arXiv](https://arxiv.org/abs/2506.12286v4)). Accepted 2026 work such as CRR reports on SWE-bench-Live and SWE-rebench ([arXiv](https://arxiv.org/abs/2609.33875)).

**Floor-effect validation null.** See claim 2.

**Uninterpretable cross-actor null.** See claim 3.

At 93 tasks and 155 checkpoints, the study is larger than RippleCP's 12 tasks, but RippleCP is itself only a preprint ([arXiv HTML](https://arxiv.org/html/2610.09088)).

Realistic homes, as of 25 Nov 2026, are these:

- **An arXiv preprint now.** This also stakes priority in a fast-moving 2026 space.
- **SANER RENE in the next cycle.** The 2027 paper deadline of 23 Oct 2026 has passed, so the next cycle falls around autumn 2027, by inference.
- **An LLM-for-code or agents workshop.** The notes did not verify any workshop CFPs.

Two routes are closed. A registered report cannot be filed retroactively for a completed study: Stage 1 must be accepted before data collection, and MSR 2027's initial deadline (20 Nov 2026) has likely passed ([MSR 2027 RR](https://2027.msrconf.org/track/msr-2027-registered-reports)). The ICSE 2027 research cycle is also closed. Main-track acceptance of the current version is unlikely.

### (b) With the planned additions

Each addition closes a specific objection, and together they change the venue class:

- **Within-actor robustness ceiling (order and paraphrase).** This converts claim 3 from ambiguous to interpretable and supplies the noise threshold RQ1's non-additivity needs.
- **Placebo controls.** Length-matched items and cross-task same-family items separate content effects from mere presence or length effects.
- **Edit-token-only AEV.** This answers the LongPPL dilution critique: averaging over a whole patch can drown out the few context-sensitive tokens ([arXiv](https://arxiv.org/abs/2410.23771)).
- **H2 failure diagnosis.** Gold-anchoring, next-action-is-edit stratification and budget truncation turn "no agreement" into an explained mechanism. Add a continuous rollout outcome so the null is no longer a floor artifact.
- **Top-up to about 291 tasks.** This narrows the probe CI enough to rule out the AUROC of about 0.6 that the current interval still allows.
- **Released corpus.** This targets ACM "Available" and "Reusable" badges ([ACM](https://www.acm.org/publications/policies/artifact-review-badging/)).
- **Post-cutoff replication and same-family second actor.** These remove the contamination and confounded-actor objections.

With the first five additions, plus the corpus release, the paper is a credible **EMSE or TOSEM** submission. With the post-cutoff replication added as well, it becomes a credible ICSE, FSE or ASE research-track submission. None of the next-cycle dates was verified. The RAG and probing framing also fits **ACL/EMNLP (main or Findings)**, where Probing-RAG, SeaKR and ProbeRAG appeared. The corpus alone could suit a datasets-and-benchmarks track; that CFP was not verified either. Without the post-cutoff replication, expect at least one main-track reviewer to score the paper down on contamination regardless of the memorization split.

## Pre-submission checklist, in priority order

| # | Item | Why it is load-bearing |
|---|---|---|
| 1 | Within-actor reliability ceiling: order and paraphrase re-runs, reporting split-half Spearman of AEV_LL | Without it, claims 2, 3 and RQ1 cannot be distinguished from estimator noise |
| 2 | Placebo controls (length-matched, cross-task same-family) | Shows AEV_LL responds to *content*, and sets the noise threshold for "harmful" and "non-additive" |
| 3 | Rework the validation null: a continuous outcome (test-pass fraction, steps-to-resolve, recovery cost), statistics on non-zero deltas only, a budget-cap sensitivity analysis, and an equivalence bound | Turns a floor-effect null into the bounded null that RENE and main tracks accept |
| 4 | Edit-token-only AEV and an unnormalized AEV ablation | Pre-empts the LongPPL dilution critique; may recover agreement, which would be a positive finding |
| 5 | Top-up to about 291 tasks; recompute the probe AUROC CI and the Fisher test with Holm across all family contrasts | The probe CI must exclude about 0.6; the test-output claim must survive correction or be labelled exploratory |
| 6 | Post-cutoff subset (SWE-bench-Live or SWE-rebench monthly) plus a SWE-Bench-Illusion-style file-path probe | The standard contamination answer in 2026 |
| 7 | Same-family second actor (e.g., another Qwen3 size), keeping Qwen2.5-14B as the cross-generation actor | Separates family effects from scale effects in the cross-actor result |
| 8 | Fairness section for baselines: training-set sizes vs MANIPLE's about 19K prompts, consistent "-style" naming, a learning curve | Pre-empts "you starved the baselines" |
| 9 | Related work rewritten around the estimator lineage (CXMI to RLCoder) and branching prior art; open every background or snippet citation | Avoids novelty over-claims and hallucinated-reference desk rejection |
| 10 | Reporting per the LLM-in-SE guidelines: exact model hashes, NF4 config, dates, session traces, deviation log as appendix | MUST-level items in the community guidelines |
| 11 | Corpus release with a Zenodo DOI, Docker snapshots, ledgers and a README | Artifact badges; RENE explicitly scores artifact availability |
| 12 | Reconciliation paragraphs: claim 5 vs MANIPLE/ORACLE-SWE; RQ1 vs SHERLOC's +5.95 pp aggregate gain; claim 3 vs CodeFilter's transfer | Each is a guaranteed reviewer question |

## Answer bank for likely objections

| Objection | Answer |
|---|---|
| "AEV_LL is just CXMI and Shapley is standard; what is new?" | Agree, and say so in the paper. The contribution is testing this widely used label in multi-turn agent states and finding it fails three validity checks. Cite FILCO, RLCoder and Nematov et al. |
| "Branching from checkpoints is CRR or RippleCP." | Yes, it is used here as an instrument, not claimed as a method. The novelty is what is intervened on (evidence delivery) and what is validated (a cheap likelihood proxy). |
| "The rollout null is a floor effect: 87% zeros and capped branches." | Point to the continuous-outcome re-analysis, the non-zero-subset statistic and the budget-cap sensitivity. The CI [-0.17, 0.14] already excludes moderate agreement. Frame it as a bounded null with an explicit equivalence margin. |
| "Cross-actor disagreement is just noise." | Point to the within-actor ceiling. If within-actor agreement is high, disagreement is model-specificity, consistent with Zhang et al. If it is low, report that the estimator is unreliable, which is itself the finding. |
| "The two actors differ in size and generation." | The same-family second actor isolates family from scale. |
| "Probes are underpowered; the CI includes 0.6." | Concede the scale limit. The claim is "no evidence of usable prediction". Report the top-up CI and a learning curve. Contrast with Silva et al.'s 0.83 AUC for *outcome* targets on similar agents to show the target, not probe capacity, is the bottleneck. |
| "Your MANIPLE-style baseline is not MANIPLE." | Agreed. It is named "-style", has a matched feature set and a stated training size. Show a learning curve; note that MANIPLE's own correct-patch rate (42%) trailed the best fixed configuration (47%). |
| "The test-output finding contradicts MANIPLE and ORACLE-SWE." | Their signals are oracle or gold-derived and measured by pass rate. Ours are agent-produced and measured by gold-edit likelihood. The result is consistent with "To Run or Not to Run" and BSG-VA. Label it exploratory after Holm. |
| "SWE-bench Lite is contaminated." | Point to the memorization split, the file-path probe and the post-cutoff replication. Also argue that contamination would make evidence *redundant*, biasing AEV toward zero rather than toward the observed harm asymmetry. |
| "Single seed; NF4 quantization." | Quantization is disclosed per the guidelines; branch seeds give some variance estimate; the reliability ceiling bounds measurement noise. The second actor is non-quantized or 8-bit if feasible. |
| "RQ1 just restates MANIPLE." | The phenomenon is replicated in agent states, and saying so is a contribution. The new part is the non-additivity test (MANIPLE ran none) and the harm asymmetry, both above a placebo-derived noise threshold. |
| "Gold edit is one of many valid patches, so likelihood of it is the wrong target." | This is a plausible mechanism for the rollout null, and the H2 gold-anchoring diagnosis tests it. It strengthens the paper's warning to retrieval-training work that uses gold-output likelihood. |

## Conclusion

The novelty in VERITAS sits at the intersection, not in any component. The paper becomes strong when it stops presenting AEV_LL as its lens and starts presenting it as its *subject*. The RAG and code-retrieval communities train selectors on gold-output likelihood (REPLUG, RECOMP, RLCoder), and coding-agent context managers are moving toward learned relevance (SWE-Pruner Pro). A preregistered demonstration that this signal is unstable across actors, unrelated to executed outcomes, and unpredictable from internals in agent states is a warning those communities need. It is also more durable than any RQ1 percentage.

The decisive experiment is cheap relative to everything else: a within-actor reliability ceiling. It determines which of two papers VERITAS is. If AEV_LL is reliable within an actor, VERITAS is about model-specific, behaviour-detached evidence value. If it is not, VERITAS is about a broken but popular proxy. Either version is publishable. Submitting before knowing which one it is would let reviewers decide for you.
