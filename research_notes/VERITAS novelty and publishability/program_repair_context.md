# Prior work on context/evidence selection, feedback value and context management for LLM program repair and SWE agents (2022-2026), relative to VERITAS

Scope note: 15 tool calls (searches plus fetches). I verified papers through the arXiv abstract pages where the sources say so. Where I relied only on search-engine summaries or aggregators, the entry says so. Well-known classics (Lost in the Middle, Shi et al. distraction, SWE-agent, OpenHands, Agentless) come from prior knowledge of stable arXiv IDs and were not re-fetched in this session. Label: [prior knowledge, not re-verified this session].

## Q1. MANIPLE / "The Fact Selection Problem": exact findings and closeness to VERITAS

### Takeaway
MANIPLE is the closest conceptual precedent and reviewers will demand it. It already shows that (a) no universal fact set exists, (b) repair success is non-monotonic in the number of facts, (c) some facts have negative average gain, and (d) the all-facts prompt loses to the best subset. It differs from VERITAS in four ways. It is single-turn and non-agentic, it is function-level with perfect localization, it uses BugsInPy rather than SWE-bench, and it measures pass@1 or plausible patches rather than per-checkpoint gold-edit likelihood. It also does not analyse fact interactions directly.

### Cited Findings
- Citation: Nikhil Parasaram, Huijie Yan, Boyu Yang, Zineb Flahy, Abriele Qudsi, Damian Ziaber, Earl T. Barr, Sergey Mechtaev, "The Fact Selection Problem in LLM-Based Program Repair," ICSE 2025 (research track), arXiv:2404.05520. The author list beyond Parasaram is from prior knowledge, and the search summary only says "Parasaram and seven co-authors, UCL", so the names need checking. — [arXiv](https://arxiv.org/abs/2404.05520v2); [ICSE 2025 listing](https://conf.researchr.org/details/icse-2025/icse-2025-research-track/131/The-Fact-Selection-Problem-in-LLM-Based-Program-Repair); [UCL Discovery](https://discovery.ucl.ac.uk/id/eprint/10214057/)
- The seven facts:
  1. buggy class declaration and docstring;
  2. signatures of used methods;
  3. failing test code;
  4. error message and stack trace;
  5. runtime variable values and types;
  6. "angelic forest" (I/O values that would make the test pass);
  7. GitHub issue.
  — [arXiv v3 HTML](https://arxiv.org/html/2404.05520v3)
- Models: GPT-3.5-Turbo (0125) and Llama3-70B. Llama3-70B ran on the training split only. — [arXiv v3](https://arxiv.org/html/2404.05520v3)
- Scale: 314 BugsInPy bugs (157 train, 157 test) plus a 32-bug pilot set, 19,228 prompts, 15 responses per prompt. — [arXiv v3](https://arxiv.org/html/2404.05520v3)
- Non-monotonicity: per-bug maximum pass@1 peaks at 3 facts (GPT-3.5) or 4 facts (Llama3-70B) and then declines. The all-facts prompt fixed 12 fewer bugs, with 8.2% lower single-attempt success, than the best subset. Prompt length correlates negatively with success. — [arXiv v3](https://arxiv.org/html/2404.05520v3)
- Facts that hurt: for GPT-3.5, Buggy Class and Used Method Signatures have negative aggregate gain (-0.03 and -0.12). Error information (stack trace) has the highest gain for both models. Every fact still uniquely fixes some bugs. — [arXiv v3](https://arxiv.org/html/2404.05520v3)
- Fact order matters much less than which facts are chosen. On the pilot set, mean pass@1 ranged 0.24-0.31 across orders versus 0.07-0.34 across subsets. There is no direct pairwise or higher-order interaction analysis. — [arXiv v3](https://arxiv.org/html/2404.05520v3)
- The MANIPLE predictor is a random forest. Its features are the fact-set bitvector, repository ID, prompt length and cyclomatic complexity, and it is trained on the top-5 fact sets. It fixed 88 of 157 test bugs, 17% more than the best fixed configuration. However, its correct-patch rate (42%) was below the best baseline's (47%). — [arXiv v3](https://arxiv.org/html/2404.05520v3); [arXiv abstract](https://arxiv.org/abs/2404.05520v2)
- Stated limitations: single-turn, zero-shot and non-conversational; function-level perfect fault localization assumed; plausible patches counted as success; Python only; two LLMs. — [arXiv v3](https://arxiv.org/html/2404.05520v3)

### Inferences
- Several VERITAS headline results restate MANIPLE's claims in a new setting rather than introducing new phenomena:
  - "the best evidence set is a proper non-empty subset at 34% of checkpoints";
  - "57% of items lower gold likelihood";
  - "more evidence is not better".
- What MANIPLE leaves open, and where VERITAS could add something:
  - mid-trajectory, per-checkpoint measurement inside multi-turn agent runs;
  - explicit testing of non-additive interactions (MANIPLE does none);
  - families produced by other models (localization hints, verifier findings), which MANIPLE does not have;
  - a likelihood-based outcome;
  - showing that a MANIPLE-style predictor drops to chance in the agentic setting.
- That last point directly challenges MANIPLE's conclusion that fact selection is learnable. It is novel, but a reviewer will ask for a careful fairness argument. MANIPLE used repository ID and complexity features with about 19K prompts. If VERITAS's MANIPLE-style predictor was trained on far fewer items, chance-level AUROC may reflect sample size rather than unpredictability.
- MANIPLE found error information/stack trace the most valuable fact. VERITAS finds bug-discriminating test output never raised gold likelihood. This is a direct tension that the paper must discuss.

### Gaps
- I did not read the final 15% of the v3 HTML, so any interaction appendix there is unchecked.
- I did not confirm whether the camera-ready ICSE version differs from v3.

## Q2. BSG-VA, SHERLOC, AgentStop, SWE-ContextBench: do they exist, and what are they?

### Takeaway
All four exist as 2026 papers, but two are recent unreviewed preprints:
- BSG-VA is a Jul 2026 arXiv preprint.
- AgentStop is an arXiv paper plus CAIS 2026.
- SHERLOC is EMNLP 2026 Main.
- "SWE-ContextBench" is an arXiv Feb 2026 benchmark about experience reuse. It is not about in-trajectory evidence value. It is easily confused with ContextBench (arXiv 2602.05892).

### Cited Findings
- **BSG-VA.** Xiaonan Xu, Wenjing Wu, "Validation Evidence in LLM Repair Agents: How Much of What Passes Actually Tests the Bug?", arXiv:2607.28871 (submitted 30 Jul 2026, cs.SE). It is a preprint, and I found no peer-reviewed venue. — [arXiv](https://arxiv.org/abs/2607.28871)
  - Method: it replays each agent validation command on the buggy state (B), the candidate state (S) and the gold fix (G), and assigns each event an evidence role: gold-aligned bug-discriminating, regression-only, or misleading.
  - Scale: 3,730 events in 643 rollouts on 110 tasks.
  - Findings: 46.0% of positive comparable events carry no bug-discriminating information. 23.8% of baseline rollouts close on purely non-discriminating evidence.
  - Intervention: bug-contrast feedback reduces evidence-inadequate closure by 7.8 pp versus an attention-matched reminder (p=0.0029) and raises bug-discriminating evidence by 7.4 pp (p=0.011), with "no detectable cost to repair success". Both effects are below the prespecified 10-pp smallest effect of interest. About a third of the effect comes from the reminder alone. The benefit replicated only with gpt-5.6-sol in an unconstrained tool loop.
  - The abstract does not name the benchmark.
- **SHERLOC.** Hovhannes Tamoyan, Sean Narenthiran, Erik Arakelyan, Mira Mezini, Boris Ginsburg, "SHERLOC: Structured Diagnostic Localization for Code Repair Agents," arXiv:2606.24820 (v1 23 Jun 2026, v2 31 Aug 2026), EMNLP 2026 Main. Code is in NVIDIA NeMo-Skills (recipes/sherloc). — [arXiv](https://arxiv.org/abs/2606.24820); [ACL Anthology](https://aclanthology.org/2026.emnlp-main.711)
  - It is a training-free localization agent that emits a structured "findings" block per predicted location.
  - Localization: 84.33% acc@1 on SWE-bench Lite and 81.27% recall@1 on Verified.
  - Downstream: injecting its findings into OpenHands or SWE-agent gives +5.95 pp average resolve rate on Verified.
  - A shuffled (wrong-instance) findings control lowers resolve rate in 9/10 cells. This control result comes from a search snippet of the PDF and was not fetched. — [arXiv PDF](https://arxiv.org/pdf/2606.24820)
- **AgentStop.** "AgentStop: Terminating Local AI Agents Early to Save Energy in Consumer Devices," Brave Software and UMass Amherst, arXiv:2605.15206 (May 2026, cs.LG), also listed in the CAIS 2026 program. — [arXiv](https://arxiv.org/abs/2605.15206); [Brave Research](https://brave.com/research/agent-stop/); [CAIS 2026](https://caisconf.org/program/2026/papers/agentstop-terminating-local-ai-agents-early-to-save-energy-in-consumer-devices/)
  - Method: a gradient-boosted tree on lightweight trace features, including token log-probabilities, frames early termination as binary prediction.
  - Results: 15-20% less wasted energy with under 5% utility drop, on Qwen3-30B-A3B, over web QA and terminal coding.
  - It beats random and min/mean log-prob threshold baselines, especially early in trajectories.
  - I did not verify the individual author names.
- **SWE-ContextBench.** Jared Zhu, Minhao Hu, Junde Wu, "SWE Context Bench: A Benchmark for Context Learning in Coding," arXiv:2602.08316 (9 Feb 2026). — [arXiv](https://www.arxiv.org/abs/2602.08316)
  - It builds on SWE-bench Lite: 300 base tasks plus 99 related tasks from issue/PR dependencies. The full version has 1,476 tasks across 51 repos and 9 languages.
  - It studies experience reuse (oracle versus autonomous retrieval, full trajectories versus summaries) and scores accuracy, time and cost.
- **ContextBench, a distinct benchmark.** Han Li et al., "ContextBench: A Benchmark for Context Retrieval in Coding Agents," arXiv:2602.05892. It measures context recall and precision against expert-annotated gold context. — [arXiv](https://arxiv.org/html/2602.05892v1)

### Inferences
- BSG-VA sits right next to VERITAS's "bug-discriminating test output" result, and reviewers will require it.
  - BSG-VA classifies validation events by whether they discriminate the bug. VERITAS measures whether such output raises gold-edit likelihood.
  - The conclusions differ in emphasis. BSG-VA finds bug-contrast feedback modestly improves evidence adequacy without hurting repair. VERITAS finds bug-discriminating output never raised gold likelihood (0/14).
  - These are reconcilable: BSG-VA's outcome is closure adequacy, not gold-edit likelihood, and its effect appears in one strong frontier model only. VERITAS should frame its result as consistent with BSG-VA's weak, model-dependent effect.
- SHERLOC's "+5.95 pp from injected findings" is positive aggregate evidence for model-opinion producers. VERITAS's per-item finding that such items often lower gold likelihood (with an 8B NF4 actor) needs to be reconciled with it.
  - A plausible explanation is actor capacity and heterogeneity: aggregate gains can coexist with many per-item harms.
  - This is an inference, not a tested claim.
- AgentStop is a stopping predictor, not an evidence-value predictor. Using its log-prob features as a value predictor is a repurposing, so VERITAS should say "AgentStop-style features" rather than imply AgentStop was designed for this.
- SWE-ContextBench is only loosely related (cross-task experience reuse). Cite it as background, but it does not threaten novelty.

### Gaps
- BSG-VA's underlying benchmark and full model list are not in the abstract; I did not read the full text.
- AgentStop author names were not verified.
- The SHERLOC shuffled-control detail comes from a search snippet only.

## Q3. Context management, condensation, distractors, execution feedback value, localization hints

### Takeaway
The literature has two strands. One manages context for cost: masking, summarization and pruning, typically showing that less context costs nothing or even helps. The other measures the value of signals: oracle signals, execution and test feedback, localization. Both strands support "more evidence is not better" in aggregate. Execution and test feedback in particular is now shown to have small or near-zero marginal value in strong agents (ISSTA 2026). None of these works measures per-item, per-checkpoint counterfactual value inside trajectories.

### Cited Findings
- **The Complexity Trap.** Tobias Lindenbauer et al. (JetBrains Research and TUM), "The Complexity Trap: Simple Observation Masking Is as Efficient as LLM Summarization for Agent Context Management," arXiv:2508.21433 (Aug 2025, revised Oct 2025), NeurIPS 2025 workshop. — [arXiv](https://arxiv.org/abs/2508.21433)
  - Setting: SWE-agent on SWE-bench Verified with 5 model configurations.
  - Masking matches or exceeds LLM summarization at roughly half the cost. For example, Qwen3-Coder 480B goes from 53.8% to 54.8%.
  - Observations are about 84% of turn tokens. There is early evidence of transfer to OpenHands.
- **SWE-Pruner.** "SWE-Pruner: Self-Adaptive Context Pruning for Coding Agents," arXiv:2601.16746 (Jan 2026). — [arXiv](https://arxiv.org/abs/2601.16746)
  - A 0.6B line-level skimmer prunes file reads and cuts 23-54% of tokens "while even improving success rates" on SWE-bench Verified. Reads are 76.1% of tokens.
  - A follow-up, SWE-Pruner Pro (arXiv:2607.18213), prunes from the backbone's own last-layer hidden states. — [arXiv](https://arxiv.org/pdf/2607.18213)
- **TraceLite**, arXiv:2610.28612: training-free trace reduction, 78.25% on Verified with 33% fewer input tokens. — [arXiv](https://arxiv.org/pdf/2610.28612)
- **"To Run or Not to Run".** Zhihao Lin, Junhua Zhu, Mingyi Zhou, Xin Wang, Zhensu Sun, Renyu Yang, David Lo, Li Li, "To Run or Not to Run: Analyzing the Cost-Effectiveness of Code Execution in LLM-Based Program Repair," ISSTA 2026, arXiv:2606.26978. — [arXiv](https://arxiv.org/abs/2606.26978)
  - Data: 7,745 leaderboard traces, plus 3,000 controlled runs on 200 SWE-bench instances with Claude Code, Codex and OpenCode.
  - Execution use: on average 8.8 test runs per task.
  - Prohibiting execution versus unrestricted execution gives a 1.25-pp resolve gap that is not significant.
  - Search snippets say reproduction execution gives limited localization benefit and validation feedback has 15-34% environment-error noise. These figures came from a search summary, not the fetched abstract.
- **ORACLE-SWE.** Kenan Li, Qirui Jin, ..., Dongmei Zhang (Microsoft and Georgia Tech, 16 authors), "ORACLE-SWE: Quantifying the Contribution of Critical/Oracle Information Signals on SWE Agents," arXiv:2604.07789 (Apr 2026, v4 Nov 2026), listed as EACL 2027 Findings. — [arXiv](https://arxiv.org/abs/2604.07789)
  - It measures 5 oracle signals: reproduction test, regression test, edit location, execution context and API usage.
  - On SWE-bench the order is Reproduction Test >> Execution Context ~ Edit Location >> API Usage >> Regression Test. Edit location synergizes with test signals. — [arXiv HTML snippet](https://arxiv.org/html/2604.07789v1)
  - The "+42-46 pp from oracle reproduction tests" figure is from a secondary write-up and was not verified. — [alphasignal](https://alphasignal.ai/news/microsoft-finds-one-signal-boosts-ai-code-fixing-agents-by-44-points)
- **"What Context Does a Coding Agent Actually Need to Act?"** Brian Sam-Bodden, arXiv:2607.09691 (Jun 2026, preprint). — [arXiv](https://arxiv.org/abs/2607.09691)
  - With oracle localization, UML skeletons and signatures resolve no more than deleting the rest of the file (N=70, McNemar p=0.75). NL summaries answer 4/45 behavioral questions versus 27/45 for source.
  - Temperature-0 API runs flip about 9% of per-instance outcomes. This noise floor is relevant to VERITAS's small-count contrasts.
- **"Investigating Test Overfitting on SWE-bench".** Ahmed et al., arXiv:2511.16858. It warns against over-reliance on tests during generation, since refining to pass even gold tests can break other functionality. — [arXiv](https://arxiv.org/html/2511.16858v2)
- **Failing-test information in classical LLM-APR.** arXiv:2506.03283 reports that failing-test information significantly boosted repair for all models. This contrasts with VERITAS. I used the search summary only. — [arXiv](https://arxiv.org/pdf/2506.03283v2)
- **Distraction from irrelevant context in code.** — [CodeFilter arXiv](https://arxiv.org/html/2508.05970v1); [RepoExec arXiv](https://arxiv.org/html/2406.11927v4)
  - "Impact-driven Context Filtering for Cross-file Code Completion" (arXiv:2508.05970) finds only a small share of retrieved chunks help and some hurt.
  - Hai et al., RepoExec, Findings of NAACL 2025 (arXiv:2406.11927), is relevant for code context effects.
- **General LLM distraction** [prior knowledge, not re-verified this session]: — [arXiv 2307.03172](https://arxiv.org/abs/2307.03172); [arXiv 2302.00093](https://arxiv.org/abs/2302.00093)
  - Liu et al., "Lost in the Middle: How Language Models Use Long Contexts," TACL 2024, arXiv:2307.03172.
  - Shi et al., "Large Language Models Can Be Easily Distracted by Irrelevant Context," ICML 2023, arXiv:2302.00093.
- **Scaffolds** [prior knowledge, not re-verified this session]: — [arXiv 2405.15793](https://arxiv.org/abs/2405.15793); [arXiv 2407.16741](https://arxiv.org/abs/2407.16741); [arXiv 2407.01489](https://arxiv.org/abs/2407.01489)
  - Yang et al., "SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering," NeurIPS 2024, arXiv:2405.15793. Its ACI design keeps only recent observations in full and collapses older ones, which is the origin of observation masking.
  - Wang et al., "OpenHands: An Open Platform for AI Software Developers as Generalist Agents," ICLR 2025, arXiv:2407.16741. Its condenser is documented in the OpenHands docs and blog, which I did not fetch.
  - Xia et al., "Agentless: Demystifying LLM-based Software Engineering Agents," arXiv:2407.01489 (FSE 2025).
- **Localization hints.**
  - On a kernel-crash benchmark (arXiv:2602.02690), oracle file hints lowered mini-SWE-agent's crash resolution rate by 6.32% while raising patch precision. This comes from a search snippet. — [arXiv](https://arxiv.org/pdf/2602.02690)
  - A localization paper reports pooled resolve rates of 44.7% baseline, 48.9-49.1% with predicted localization and 52.4% with gold localization. The snippet was attributed to the 2604.07789 page, so the attribution is uncertain.

### Inferences
- VERITAS's "57% of items lower gold likelihood" is consistent with, and in spirit anticipated by, several lines of work:
  - masking and pruning results (removing observations does not hurt and sometimes helps);
  - code-completion filtering (most retrieved chunks are unhelpful and some hurt);
  - classic distraction work.
- The novelty is the unit of analysis: individual evidence items at a mid-trajectory checkpoint, measured counterfactually. The phenomenon itself is not new.
- On test and execution feedback, VERITAS's negative result aligns with "To Run or Not to Run" (near-zero marginal value of execution in strong agents). It conflicts with ORACLE-SWE (reproduction tests dominate), MANIPLE (error information is the best fact) and 2506.03283.
- One reconciliation VERITAS should test or discuss is the difference between oracle and agent-generated signals. ORACLE-SWE's oracle reproduction tests are gold-derived. VERITAS's bug-discriminating outputs are produced inside the trajectory. Gold-edit likelihood under an 8B actor may also differ from end-to-end resolve rate.

### Gaps
- I did not fetch the OpenHands condenser documentation or the full "To Run or Not to Run" paper (per-instance harm analysis).
- I found no study that injects deliberately wrong localization hints into SWE agents and measures harm.

## Q4. Counterfactual value of individual context items inside SWE-agent trajectories, compared across LLMs on identical states

### Takeaway
I found no paper that does per-item counterfactual valuation of evidence items at checkpoints inside SWE-agent trajectories. I also found none that compares that value across different LLMs on identical frozen states. The nearest works are ORACLE-SWE, SCAE/2608.22960, "What Context Does a Coding Agent Need", BSG-VA and generic trajectory-attribution methods. This looks like VERITAS's strongest novelty claim, but it rests on absence of evidence from about 15 searches.

### Cited Findings
- **SCAE.** Jiawei He et al., "What Process Evaluation of Coding Agents Actually Measures: Action, Task, and Step Are Three Different Levels," arXiv:2608.22960 (Aug 2026, preprint). — [arXiv](https://arxiv.org/abs/2608.22960)
  - SCAE is a replay-based, structural-causal-model step attributor over 499 SWE-bench Verified file-localization episodes. A search snippet adds 8 continuations from each of 190 prefixes.
  - The outcome is gold-file recall, not repair. It attributes agent steps, not evidence items.
  - It reports that full-trace judges show collider bias and that process evaluation often measures semantic relevance rather than causal contribution.
- **Generic attribution.** "Cost-Utility Alignment in LLM Agent Trajectories" (arXiv:2608.26195) describes intervention-based attribution: delete or neutralize an event, rerun, and measure utility change. It cites a "CAR" method that uses Shapley values for redundant or synergistic events. This is from a search snippet; I did not verify it, and the CAR paper itself was not located. — [arXiv](https://arxiv.org/pdf/2608.26195)
- **ORACLE-SWE** adds or removes signal types (oracle versus agent-extracted) at the task level, not per item and per checkpoint. — [arXiv](https://arxiv.org/abs/2604.07789)
- **ContextBench** (2602.05892) measures retrieval recall and precision against gold context. That is relevance, not counterfactual value. — [arXiv](https://arxiv.org/html/2602.05892v1)

### Inferences
- VERITAS's distinctive contributions relative to found prior art:
  - per-item and per-checkpoint counterfactual valuation using gold-edit likelihood;
  - subset search showing non-additive interactions inside agent states (MANIPLE did not test interactions);
  - the predictor-at-chance result spanning MANIPLE-style, SHERLOC-style, self-judge, AgentStop-style and hidden-state probes.
- The hidden-state probe at chance is interesting against SWE-Pruner Pro, which claims backbone hidden states encode line relevance.
- SCAE's finding that "judges measure semantic relevance rather than causal contribution" is supporting prior evidence for VERITAS's self-judge failure. Cite it.
- The task mentions comparing value across LLMs on identical states. VERITAS as described uses one actor (SWE-Lego-Qwen3-8B NF4). If VERITAS does not do cross-model comparison, it cannot claim that novelty. If it does, I found no prior work doing it.

### Gaps
- Uncovered sources: Semantic Scholar was not queried directly, and there was no exhaustive sweep of ICSE/FSE/ASE 2026 proceedings, so a closer work could exist.
- I did not locate the CAR paper.

## Q5. Work showing bug-discriminating or failing-test information does not help or hurts LLM repair

### Takeaway
No controlled study found shows that bug-discriminating test output hurts repair. The evidence divides three ways:
- Mostly positive: MANIPLE, 2506.03283, ORACLE-SWE.
- Weak or model-dependent: BSG-VA.
- Near-zero marginal value of execution overall: "To Run or Not to Run".
Overfitting cautions (Ahmed et al.) give a mechanism by which tests can mislead. VERITAS's 0/14 versus 6/19 result (Fisher p=0.027) would be a new and contrarian finding, but it is small-N and needs strong caveats.

### Cited Findings
- MANIPLE: error message and stack trace has the highest aggregate gain for both models, and the failing-test code fact is included. — [arXiv v3](https://arxiv.org/html/2404.05520v3)
- arXiv:2506.03283: failing-test information "significantly boosted" repair for all models (search summary). — [arXiv](https://arxiv.org/pdf/2506.03283v2)
- BSG-VA: bug-contrast feedback gives modest evidence-adequacy gains, no detectable repair cost, and benefit with only one model and scaffold. — [arXiv](https://arxiv.org/abs/2607.28871)
- "To Run or Not to Run": prohibiting execution costs only about 1.25 pp (not significant). — [arXiv](https://arxiv.org/abs/2606.26978)
- Ahmed et al.: test overfitting on SWE-bench, with the caution against over-reliance on tests. — [arXiv](https://arxiv.org/html/2511.16858v2)
- "Aligning the Objective of LLM-based Program Repair" (arXiv:2404.08877): failing-test inputs can lead LLMs to produce patches that only pass the specific test (search snippet). — [arXiv](https://arxiv.org/pdf/2404.08877)
- Regression-repair study arXiv:2506.13182: misdirection from test names or error signals caused wrong diagnoses (search snippet). — [arXiv](https://arxiv.org/pdf/2506.13182)

### Inferences
- A reviewer will raise three points:
  1. The n=14 versus 19 contrast is small, and there is a roughly 9% outcome-flip noise floor (2607.09691), so this needs multiplicity correction across 6 families.
  2. The finding conflicts with ORACLE-SWE and MANIPLE, so the outcome measure (gold-edit likelihood under an 8B NF4 actor versus resolve rate) must be justified.
  3. BSG-VA's result (helps only gpt-5.6-sol) suggests effects depend on actor capacity, so the single-actor design limits generality.

### Gaps
- I found no controlled "with versus without failing-test output" ablation inside multi-turn SWE agents that measures harm.

## Reviewer must-cite list (priority order)
1. Parasaram et al., MANIPLE, ICSE 2025 (arXiv:2404.05520): the direct conceptual precursor.
2. Xu and Wu, BSG-VA (arXiv:2607.28871): the same "bug-discriminating" concept and gold replay.
3. Li et al., ORACLE-SWE (arXiv:2604.07789, EACL 2027 Findings): signal-value comparison on SWE agents.
4. Lin et al., "To Run or Not to Run," ISSTA 2026 (arXiv:2606.26978): value of execution feedback.
5. Lindenbauer et al., The Complexity Trap (arXiv:2508.21433): observation masking.
6. Tamoyan et al., SHERLOC, EMNLP 2026 (arXiv:2606.24820): the localization/verifier-findings producer used as a baseline.
7. AgentStop (arXiv:2605.15206): the log-prob predictor baseline.
8. SWE-Pruner and SWE-Pruner Pro (arXiv:2601.16746, 2607.18213): learned and hidden-state relevance.
9. He et al., SCAE (arXiv:2608.22960): replay-based step attribution and judge bias.
10. Sam-Bodden (arXiv:2607.09691): context needs and the noise floor.
11. Background: SWE-agent (2405.15793), OpenHands (2407.16741), Agentless (2407.01489), Lost in the Middle (2307.03172), Shi et al. 2023 (2302.00093), CodeFilter (2508.05970), Ahmed et al. test overfitting (2511.16858), SWE-ContextBench (2602.08316) and ContextBench (2602.05892).
