# Prior art for VERITAS's AEV_LL estimator: likelihood-based context utility, subset/Shapley context attribution, and whether likelihood proxies predict downstream success

Verification legend. **[V]** means I checked the claim this session against the primary source (arXiv abstract or HTML, ACL Anthology, ar5iv). **[K]** means it comes from my background knowledge of the paper and was not re-fetched this session. The arXiv IDs and venues are given as I remember them, so check them before they go into a camera-ready bibliography. **[S]** means it comes from a search-engine snippet or summary of the paper, not the full text.

VERITAS estimator under review: AEV_LL(S) = log p(gold edit | h + S) − log p(gold edit | h). It is teacher-forced and length-normalized, computed at an intermediate checkpoint of a multi-turn repair agent, over all 2^|G| subsets of evidence families, with exact Shapley values and per-item singles. Measured agreement with branched-rollout outcomes: Spearman −0.03.

---

## Q1. CXMI (Fernandes et al., ACL 2021): exact definition, and how close is AEV_LL to it?

### Takeaway
AEV_LL is, in form, a per-instance (pointwise) CXMI. It is a log-likelihood ratio of the **gold/reference** target with versus without a context block, computed with the **same model**. The VERITAS-specific changes are these: length normalization, an agent checkpoint (history h) as the "source", a gold *edit* as the target, and evaluation over many context subsets instead of a single all-or-nothing context. A reviewer would treat the estimator itself as CXMI or pointwise V-information, not as a new metric.

### Cited Findings
- **[V]** Fernandes, P., Yin, K., Neubig, G., Martins, A. F. T. "Measuring and Increasing Context Usage in Context-Aware Machine Translation." ACL-IJCNLP 2021 (Vol. 1), pp. 6467–6478. arXiv:2105.03482. — [arXiv](https://arxiv.org/abs/2105.03482)
- **[V]** Definition: CXMI(C→Y|X) = H_{q_MT_A}(Y|X) − H_{q_MT_C}(Y|X,C). It is estimated on a held-out set of N pairs as −(1/N) Σ_i log[ q_A(y^(i)|x^(i)) / q_C(y^(i)|x^(i),C^(i)) ]. That is the average of log q(y|x,C) − log q(y|x) evaluated on the **reference** translations y^(i). — [ar5iv](https://ar5iv.labs.arxiv.org/html/2105.03482)
- **[V]** A single model is used with and without context (q_A = q_C = q_MT), so the information gain is attributable to the context. The per-sentence summand is used as a per-sample CXMI in their analyses, and per-word CXMI is mentioned in passing. — [ar5iv](https://ar5iv.labs.arxiv.org/html/2105.03482)
- **[V]** CXMI extends XMI from Bugliarello, Mielke, Anastasopoulos, Cotterell, Okazaki, "It's Easier to Translate out of English than into it: Measuring Neural Translation Difficulty by Cross-Mutual Information," ACL 2020, pp. 1640–1649. XMI(X→Y) = H_LM(Y) − H_MT(Y|X). — [ar5iv (citation in Fernandes et al.)](https://ar5iv.labs.arxiv.org/html/2105.03482)
- **[K]** Follow-up: Fernandes, Yin, Liu, Martins, Neubig, "When Does Translation Require Context? A Data-driven, Multilingual Exploration," ACL 2023, arXiv:2109.07446. It introduces **P-CXMI** (pointwise, per-sentence and per-word CXMI) and uses it to find the phenomena that need context. This is the most direct "pointwise CXMI" citation. — [arXiv](https://arxiv.org/abs/2109.07446)
- **[V]** FILCO adopted CXMI as a context-span utility for RAG, in ratio form f_cxmi(t,e) = M_gen(o | t ⊕ q) / M_gen(o | q), where o is the **expected (gold) output**. — [arXiv HTML 2311.08377](https://arxiv.org/html/2311.08377)

### Inferences
- AEV_LL({S}) for a single subset is the same quantity as pointwise CXMI / P-CXMI with C = S and X = agent history h, apart from length normalization. Length normalization turns it into a per-token average, which FILCO and P-CXMI per-word variants also use or come close to. AEV_LL for a non-empty S against the empty set is the CXMI of that S. **Same estimator. The new parts are the domain and the subset game, not the formula.**
- The differences VERITAS can honestly claim are these: (i) the target is a gold *patch/edit* inside a multi-turn agent state, not a sentence or QA answer; (ii) the value function is defined over all 2^|G| subsets and decomposed with Shapley; (iii) it is validated against branched-rollout outcomes.

### Gaps
- I did not re-verify the exact P-CXMI formula in the ACL 2023 paper this session.

---

## Q2. Which prior works use gold-output likelihood as the utility label for context selection, retrieval training, or compression?

### Takeaway
Using "log p(gold output | input + context)", or its gain over no-context, as the utility or supervision signal for a piece of context is standard practice in RAG and in-context-learning work from 2021 to 2025. The list includes EPR, REPLUG-LSR, Atlas perplexity distillation and LOOP, FILCO-CXMI, RECOMP, and RLCoder (the code case). PVI is its information-theoretic generalization. None of these is a VERITAS-specific invention.

### Cited Findings
- **[V] FILCO.** Wang, Z., Araki, J., Jiang, Z., Parvez, M. R., Neubig, G. "Learning to Filter Context for Retrieval-Augmented Generation." arXiv:2311.08377 (2023). It compares three silver-label measures for choosing context spans: StrInc, Lexical F1, and CXMI (gold-output probability ratio). — [arXiv HTML](https://arxiv.org/html/2311.08377)
  - **[V]** CXMI is **not uniformly best**. StrInc wins on NQ (Flan-T5 44.7, Llama 2 43.3) and TQA (Flan-T5 59.2; ties CXMI at 60.7 with Llama 2). Lexical wins on WoW (69.3 / 66.0) and on ELI5 with Llama 2 (78.8 vs. CXMI 72.8). CXMI wins on HotpotQA (60.0 / 61.3), FEVER (95.8 / 92.3), and ELI5 with Flan-T5 (74.2). The paper notes CXMI "can overcome the lexical barrier and is applicable to all tasks, however at the cost of more computation." It does not explicitly say that CXMI underperforms. — [arXiv HTML](https://arxiv.org/html/2311.08377)
  - **[V]** There is an internal inconsistency: the text sets the CXMI threshold λ = 0.0, but footnote 4 says 1.0 worked best. — [arXiv HTML](https://arxiv.org/html/2311.08377)
- **[K] REPLUG / LSR.** Shi, W., Min, S., Yasunaga, M., Seo, M., James, R., Lewis, M., Zettlemoyer, L., Yih, W. "REPLUG: Retrieval-Augmented Black-Box Language Models." NAACL 2024, arXiv:2301.12652. In LSR (LM-Supervised Retrieval), each retrieved document is scored by the frozen LM's likelihood of the **ground-truth continuation** given that document. The softmax over documents is the target distribution, and the retriever is trained to match it by minimizing KL. — [arXiv](https://arxiv.org/abs/2301.12652)
- **[S]** A CIKM/EMNLP 2025 utility paper describes REPLUG as using "the likelihood of the ground-truth answer given each passage … as its utility label." — [Utility-Focused LLM Annotation, EMNLP 2025](https://aclanthology.org/2025.emnlp-main.88.pdf)
- **[K] EPR.** Rubin, O., Herzig, J., Berant, J. "Learning To Retrieve Prompts for In-Context Learning." NAACL 2022, arXiv:2112.08633. Each candidate demonstration e is scored by a scoring LM's probability of the **gold output** y given (e, x). The top and bottom candidates become positive and negative examples for contrastive training of a dense retriever. — [arXiv](https://arxiv.org/abs/2112.08633)
- **[K] Atlas.** Izacard, G., Lewis, P., Lomeli, M., Hosseini, L., Petroni, F., Schick, T., Dwivedi-Yu, J., Joulin, A., Riedel, S., Grave, E. "Atlas: Few-shot Learning with Retrieval Augmented Language Models." JMLR 2023, arXiv:2208.03299. Its retriever objectives are Attention Distillation, EMDR², **Perplexity Distillation** (the target is the softmax over documents of the LM's log-likelihood of the gold output given each single document), and **LOOP, Leave-One-Out Perplexity distillation** (how much the gold-output likelihood *drops* when each document is removed from the full set). LOOP is a leave-one-out subset marginal, one step short of Shapley. — [arXiv](https://arxiv.org/abs/2208.03299)
- **[K]** Izacard, G., Grave, E. "Distilling Knowledge from Reader to Retriever for Question Answering." ICLR 2021, arXiv:2012.04584. This is the earlier reader-signal-to-retriever distillation (attention-based). — [arXiv](https://arxiv.org/abs/2012.04584)
- **[K] RECOMP.** Xu, F., Shi, W., Choi, E. "RECOMP: Improving Retrieval-Augmented LMs with Compression and Selective Augmentation." ICLR 2024, arXiv:2310.04408. The extractive compressor is trained with labels set by which sentence maximizes the LM's likelihood of the **gold** output (relative to no context). This is explicitly a gold-likelihood utility for selecting context. — [arXiv](https://arxiv.org/abs/2310.04408)
- **[K] Pointwise V-information (PVI).** Ethayarajh, K., Choi, Y., Swayamdipta, S. "Understanding Dataset Difficulty with V-Usable Information." ICML 2022, arXiv:2110.08420. PVI(x→y) = −log₂ g'[∅](y) + log₂ g[x](y), the log-probability of the **gold label** with input minus without input. Here g and g' are models from family V fine-tuned with and without the input. It builds on Xu, Zhao, Song, Stewart, Ermon, "A Theory of Usable Information under Computational Constraints," ICLR 2020, arXiv:2002.10689. — [arXiv](https://arxiv.org/abs/2110.08420)
- **[K]** Other LM-likelihood retriever-training signals: In-Context RALM (Ram et al., TACL 2023, arXiv:2302.00083), with LM-scored reranking; AAR (Yu et al., ACL 2023), with LM-preference-based retriever adaptation; and UPR (Sachan et al., EMNLP 2022, arXiv:2204.07496). UPR uses log p(question | passage), the reverse direction. — [In-Context RALM](https://arxiv.org/abs/2302.00083), [UPR](https://arxiv.org/abs/2204.07496)
- **[V] Code case: RLCoder.** Wang, Y., et al. (Sun Yat-sen Univ. / Huawei). "RLCoder: Reinforcement Learning for Repository-Level Code Completion." ICSE 2025, arXiv:2407.19487. The retriever is trained with the **(weighted) perplexity of the target code** given each retrieved candidate as the reward, so usefulness is judged by how much the candidate lowers the ground-truth completion's perplexity. Identifier and API tokens get extra weight. The paper reports +12.2% EM over prior methods on CrossCodeEval and RepoEval. — [arXiv](https://arxiv.org/abs/2407.19487), [ICSE 2025](https://conf.researchr.org/details/icse-2025/icse-2025-research-track/24/RLCoder-Reinforcement-Learning-for-Repository-Level-Code-Completion)
- **[S]** Follow-up AlignCoder (arXiv:2601.19697) also uses a target-code-perplexity reward for repo-level retrieval. — [arXiv](https://arxiv.org/html/2601.19697v1)

### Inferences
- The idea of labeling a context piece by how much it raises the teacher-forced likelihood of the gold output has a heavy prior record: EPR 2022, Atlas PD/LOOP 2022, REPLUG 2023, FILCO 2023, RECOMP 2024, RLCoder 2024/25. RLCoder shows it has already been carried into repository-level code. VERITAS cannot claim the estimator as a contribution. The defensible framing is that VERITAS **tests** this widely used proxy in a multi-turn repair agent and finds it fails.
- Relation to VERITAS:
  - EPR, REPLUG, and Atlas-PD score single items. That is similar to VERITAS's per-item singles.
  - Atlas-LOOP is leave-one-out, which is a subset marginal.
  - FILCO-CXMI is the closest formula match, applied to span selection.
  - PVI is the theoretical parent. Its difference is that PVI uses separately *fine-tuned* models for the null and full input, while VERITAS uses one frozen model.

### Gaps
- I did not re-fetch REPLUG, EPR, Atlas, RECOMP, or PVI this session, so formula details are [K].
- I found no paper that applies gold-likelihood context utility at an *intermediate checkpoint of a multi-turn agent*.

---

## Q3. Has exhaustive subset evaluation plus Shapley over context sources (or LOO context attribution) already been done?

### Takeaway
Yes, for RAG and for agent tools. Exact Shapley over retrieved documents has been computed and compared with LOO, KernelSHAP, and ContextCite (Nematov et al. 2025). Shapley over agent tools exists (AgentSHAP 2025). ContextCite does ablation-based context attribution with sparse linear surrogates. **But most of these attribute the model's *own generated response*, not a gold reference. VERITAS's gold-edit likelihood as the game's value function is the less common choice.** Exhaustive Shapley over a small number of *evidence families* in a coding agent, validated against rollouts, does not appear in what I found.

### Cited Findings
- **[V] ContextCite.** Cohen-Wang, B., Shah, H., Georgiev, K., Madry, A. "ContextCite: Attributing Model Generation to Context." arXiv:2409.00729 (2024). Published at NeurIPS 2024 [K: the venue was not on the arXiv page]. — [arXiv](https://arxiv.org/abs/2409.00729)
  - **[V]** Sources are sentences, and ablation removes their tokens. The target is the logit-scaled probability of the **model's own generated response**, not gold. The surrogate is a linear model fit with Lasso (α = 0.01) on uniformly sampled ablation vectors, at 32 to 256 ablations. Evaluation uses the top-k log-prob drop and the **Linear Datamodeling Score (LDS)**, the Spearman correlation between predicted and actual ablation effects. Baselines are leave-one-out (described as an oracle for top-1 but costly), attention, gradient norm, and semantic similarity. SHAP and LIME are discussed but not evaluated. — [arXiv HTML](https://arxiv.org/html/2409.00729)
- **[V/S] Source Attribution in RAG.** Nematov, I., Kalai, T., Kuzmenko, E., Fugagnoli, G., Sacharidis, D., Hose, K., Sagi, T. arXiv:2507.04480 (Jul 2025). [V] for authors and title. **[S]** The retrieved documents are players. A subset's utility is how well the LLM reproduces its full-context answer from that subset. The study compares **exact Shapley** with LOO, KernelSHAP, and ContextCite, and finds KernelSHAP and ContextCite approximate exact values best. It notes that Shapley axioms are often violated in practice because of redundancy, complementarity, and synergy. It finds position bias, with earlier documents scoring higher even when they are duplicates. — [arXiv](https://arxiv.org/abs/2507.04480), [HTML](https://arxiv.org/html/2507.04480v1)
- **[S]** MaxShapley (arXiv:2512.05958): a linear-cost Shapley special case for fair attribution of documents in generative search. — [arXiv](https://arxiv.org/html/2512.05958v1)
- **[S]** RAG-E (arXiv:2601.21803): an auditing framework using Shapley for autoregressive generators. It addresses KernelSHAP instability with overlapping documents and proposes a Weighted Attribution-Relevance Gap. — [arXiv](https://arxiv.org/pdf/2601.21803)
- **[S]** Shapley Context Pruning (arXiv:2607.16209): sentence-level Shapley values used to rerank and prune retrieved context. — [arXiv](https://arxiv.org/pdf/2607.16209)
- **[S] AgentSHAP.** arXiv:2512.12597 (Dec 2025). Each **tool** of an LLM agent is a player, and contributions are estimated by Monte Carlo subset sampling. It is evaluated on API-Bank with GPT-4o-mini and ships in the TokenSHAP library. — [arXiv](https://arxiv.org/abs/2512.12597v1)
- **[S]** Other agent credit-assignment work using Shapley: SHARP (arXiv:2602.08335, Shapley credit across agents in tool-integrated multi-agent RL), arXiv:2511.10687 (Shapley plus process reward for message-level credit), and SkillShapley (arXiv:2608.13173, step and skill attribution). Causal Agent Replay (arXiv:2606.08275) does counterfactual replay attribution of agent failures without Shapley. TRACE (arXiv:2608.09153; Zhao, Misra, Pandey) does causal attribution of agent dissatisfaction to context components (skills, knowledge bases, tools, prompts) through textual gradients. **[V]** for TRACE's abstract, which does not mention SWE-bench or coding. — [AgentSHAP](https://arxiv.org/html/2512.12597v1), [SHARP](https://arxiv.org/html/2602.08335v1), [CAR](https://arxiv.org/pdf/2606.08275), [TRACE](https://arxiv.org/abs/2608.09153)
- **[K]** Older foundations a reviewer will expect:
  - Ghorbani & Zou, "Data Shapley: Equitable Valuation of Data for Machine Learning," ICML 2019, arXiv:1904.02868.
  - Lundberg & Lee, "A Unified Approach to Interpreting Model Predictions (SHAP)," NeurIPS 2017, arXiv:1705.07874.
  - Pruthi et al., "Estimating Training Data Influence by Tracing Gradient Descent (TracIn)," NeurIPS 2020, arXiv:2002.08184.
  - Ilyas et al., "Datamodels: Predicting Predictions from Training Data," ICML 2022, arXiv:2202.00622, the origin of LDS-style evaluation.
  - Park et al., "TRAK," ICML 2023, arXiv:2303.14186.
  - TokenSHAP (Goldshmidt & Horovicz, arXiv:2407.10114).
  - Liu et al., "AttriBoT" (efficient LOO context attribution, arXiv:2411.15102).

  TracIn, TRAK, and Datamodels attribute to *training* data, not context, so they are relevant only by analogy. — [Data Shapley](https://arxiv.org/abs/1904.02868), [ContextCite](https://arxiv.org/abs/2409.00729)

### Inferences
- Exhaustive 2^|G| Shapley over context sources is **not new as a method**, since Nematov et al. compute exact Shapley for RAG documents. VERITAS's tractability argument (small |G| of evidence *families*) mirrors the standard small-n exact-Shapley setup. The novelty claim must rest on (a) the agent-checkpoint setting, (b) the gold-edit value function, and (c) the comparison of Shapley-of-likelihood against Shapley or rank of *rollout outcomes*.
- ContextCite's LDS validates attribution against **the same quantity** (log-prob under ablation), not against task success. VERITAS's rollout check is a stronger and different validity test. This difference should be stated explicitly.
- Nematov et al.'s finding that Shapley axioms are often violated (redundancy and synergy) and that position bias exists gives VERITAS a ready-made explanation route for low or negative agreement.

### Gaps
- I could not confirm from the full text of Nematov et al. whether the value function is likelihood-of-response or a similarity metric, or the exact n used. AgentSHAP's value function (likely response similarity) is also unverified.
- I did not search the "DemoShapley" or in-context-example Shapley line (e.g., arXiv:2410.07074 [K]). Its relevance to demonstration selection is likely adjacent.

---

## Q4. Has likelihood-of-gold utility been validated against downstream success, and do perplexity or likelihood proxies fail?

### Takeaway
The evidence points mostly toward "imperfect proxy", but **direct head-to-head tests of gold-likelihood utility against downstream outcome are rare**. The related evidence is:
- FILCO's CXMI-selected context loses to string or lexical heuristics on several tasks.
- Raw perplexity is uncorrelated with long-context task scores (LongPPL).
- Outcome-based document utility (eRAG) tracks end-to-end performance better than relevance labels.
- Answer-likelihood measures show only modest correlations (Spearman around 0.25 to 0.30) with answer quality in recent RAG performance-prediction work.
- Codex showed that reference-similarity metrics mis-rank functionally correct code.

I found no paper that reports a near-zero or negative rank correlation between gold-likelihood context utility and *agent* task outcomes. VERITAS's −0.03 would be a new data point.

### Cited Findings
- **[V] LongPPL.** Fang, L., et al. "What is Wrong with Perplexity for Long-context Language Modeling?" ICLR 2025, arXiv:2410.23771. Standard PPL shows "almost no correlation" with LongBench scores. PPL on answer and key tokens tracks performance, and LongPPL (key tokens found by contrasting long and short context) reaches Pearson −0.96. — [arXiv](https://arxiv.org/abs/2410.23771), [ICLR](https://iclr.cc/virtual/2025/poster/28884)
  - Mechanism relevant to VERITAS: averaging over all tokens dilutes the few context-dependent tokens. Length-normalized AEV_LL over a whole gold patch may suffer the same dilution.
- **[K]** Hu, Y., et al. "Can Perplexity Reflect Large Language Model's Ability in Long Text Understanding?" ICLR 2024 Tiny Papers, arXiv:2405.06105. It finds no correlation between PPL and long-text understanding. — [arXiv](https://arxiv.org/abs/2405.06105)
- **[V] FILCO** reports mixed downstream results for CXMI-based selection. See the numbers in Q2. — [arXiv HTML](https://arxiv.org/html/2311.08377)
- **[S/K] eRAG.** Salemi, A., Zamani, H. "Evaluating Retrieval Quality in Retrieval-Augmented Generation." SIGIR 2024, arXiv:2404.13781 [K for ID and venue]. Each document is labeled by the LLM's **downstream metric** when that document is used. Relevance labels show "a small correlation" with downstream RAG performance, and eRAG correlates better. This is an outcome-based alternative to likelihood labels. — [UMass PDF](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=1494)
- **[V] LLM-Specific Utility for RAG.** Zhang, H., Bi, K., Guo, J., Zhang, J., Wang, S., Yin, D., Cheng, X. arXiv:2510.11358 (CIKM 2026). Gold utility is the change in answer **accuracy** with versus without a passage, so it is outcome-based. Likelihood utility is P(pseudo-answer | q, d). The paper reports no direct agreement statistic between the two. Likelihood ranking gets NDCG@5 against gold utility of 61.28 to 64.27 overall (comparable to verbalized ranking) and gives small downstream gains (for example, Llama3.1-8B top-5: 58.40 vs. 57.53 for the retrieval baseline), below listwise verbalized ranking (Qwen3-8B 60.81). It is sensitive to pseudo-answer quality. — [arXiv HTML](https://arxiv.org/html/2510.11358v3)
- **[S]** "Predicting Retrieval Utility and Answer Quality in RAG" (arXiv:2601.14546) reports answer-likelihood and confidence features correlating with answer quality at Spearman ρ of roughly 0.25 to 0.30, and more weakly with retrieval utility. It attributes this to the interaction between documents and the model's parametric knowledge. — [arXiv](https://arxiv.org/pdf/2601.14546)
- **[V]** Codex: Chen, M., et al. "Evaluating Large Language Models Trained on Code." arXiv:2107.03374 (2021). Functionally inequivalent generated programs often score higher BLEU than functionally equivalent ones, so reference-similarity is a poor correctness proxy. This is about BLEU, not teacher-forced likelihood. — [arXiv](https://arxiv.org/pdf/2107.03374)
- **[K]** Related "likelihood ≠ quality" literature: Holtzman et al., "The Curious Case of Neural Text Degeneration," ICLR 2020, arXiv:1904.09751; Zhang, Duckworth, Ippolito, Neelakantan, "Trading Off Diversity and Quality in NLG" (the "likelihood trap"), HumEval 2021, arXiv:2004.10450; Schaeffer, Miranda, Koyejo, "Are Emergent Abilities of LLMs a Mirage?" NeurIPS 2023, arXiv:2304.15004 (continuous log-likelihood metrics and discrete success metrics behave differently). — [Holtzman](https://arxiv.org/abs/1904.09751), [Schaeffer](https://arxiv.org/abs/2304.15004)
- **[K]** Exposure bias, the teacher-forcing vs. free-running gap (Ranzato et al., ICLR 2016, arXiv:1511.06732), is the standard mechanistic reason teacher-forced gold likelihood can diverge from sampled outcomes. — [arXiv](https://arxiv.org/abs/1511.06732)

### Inferences
- VERITAS's null or negative result (ρ = −0.03) fits a growing body of "proxy-validity" negatives: PPL vs. long-context performance, CXMI vs. string heuristics, likelihood vs. LLM-specific accuracy utility. It goes further, into multi-step agents, where the gap should be larger. The reason is that the gold edit is one of many valid patches, and the rollout outcome depends on later tool use and exploration, not on next-patch likelihood.
- LongPPL's key-token insight suggests a concrete ablation reviewers may ask for: compute AEV_LL only on edit-critical tokens (changed lines or identifiers, similar to RLCoder's weighted PPL), or without length normalization, and check whether agreement recovers.

### Gaps
- I found no paper that directly measures rank agreement between gold-likelihood context utility and downstream EM or accuracy at the instance or item level, with a reported correlation coefficient. arXiv:2510.11358 comes closest but reports NDCG, not correlation.
- I found no study that tests teacher-forced reference likelihood against pass@k or resolve-rate for code (search returned nothing direct).

---

## Q5. Have these estimators been applied to code generation, program repair, or multi-turn agents?

### Takeaway
They have been applied to code: likelihood or perplexity utility in RLCoder and AlignCoder for repo-level completion. The single-turn retrieval-utility line also includes code. They have **not** been applied, in anything I found, to multi-turn repair agents at intermediate checkpoints. Agent work on context or tool value uses outcome-based ablations (context-file studies, SWE-Pruner) or Shapley over response-similarity or reward (AgentSHAP, SHARP), not gold-patch likelihood.

### Cited Findings
- **[V]** RLCoder (ICSE 2025, arXiv:2407.19487) uses target-code perplexity as the retrieval reward for repo-level completion. — [arXiv](https://arxiv.org/abs/2407.19487)
- **[S]** AlignCoder (arXiv:2601.19697) uses a target-code perplexity reward model. — [arXiv](https://arxiv.org/html/2601.19697v1)
- **[K]** Repoformer (Wu, D., et al., "Repoformer: Selective Retrieval for Repository-Level Code Completion," ICML 2024, arXiv:2403.10059) labels whether retrieval helps by an **outcome** criterion (edit-similarity improvement of the completion), not likelihood. It is a useful contrast. — [arXiv](https://arxiv.org/abs/2403.10059)
- **[S]** Agent context ablations on SWE-bench-style tasks: "Do Context Files Help Coding Agents? A Two-Agent Ablation Study" (arXiv:2607.27250) reports a bounded null, with correctness effects of at most 10 pp (Claude) and at most 15 pp (Codex). SWE-Pruner (arXiv:2601.16746) does context pruning for coding agents. SWE-ContextBench (arXiv:2602.08316) studies context reuse. All of these measure **outcomes** (resolve rate), not likelihood. — [2607.27250](https://arxiv.org/html/2607.27250v1), [SWE-Pruner](https://arxiv.org/pdf/2601.16746), [SWE-ContextBench](https://arxiv.org/abs/2602.08316)
- **[S]** AgentSHAP (tools), SHARP and arXiv:2511.10687 (multi-agent credit), SkillShapley (steps), TRACE (context components; non-coding production agents). — see Q3.

### Inferences
- A defensible novelty statement for VERITAS: *"To our knowledge, the first exhaustive Shapley decomposition of a CXMI- or PVI-style gold-likelihood context value over evidence families at intermediate checkpoints of a multi-turn repository-repair agent, and the first test of that estimator against branched-rollout outcomes, which shows near-zero agreement."* Claiming the estimator, or the Shapley-over-context method, as new would be rejected.
- **Citations a reviewer would demand.** Must-cite:
  - Fernandes et al. 2021 (CXMI) and Fernandes et al. 2023 (P-CXMI)
  - Bugliarello et al. 2020 (XMI)
  - Ethayarajh et al. 2022 (PVI) and Xu et al. 2020 (V-information)
  - FILCO 2023
  - REPLUG 2023/24
  - EPR 2022
  - Atlas 2023 (PD and LOOP)
  - RECOMP 2024
  - RLCoder 2025 (the code precedent)
  - ContextCite 2024
  - Nematov et al. 2025 (exact Shapley for RAG)
  - Data Shapley 2019 and SHAP 2017
  - LongPPL 2025 (proxy failure)
  - eRAG 2024 (outcome-based utility)

  Should-cite: AgentSHAP 2025, Repoformer 2024, Codex 2021 (BLEU vs. functional correctness), Schaeffer et al. 2023, Datamodels/LDS 2022, and arXiv:2510.11358.

### Gaps
- Coverage of the 2026 agent-attribution literature is thin and snippet-based. A targeted search on "counterfactual rollout value of information LLM agent" and "branching rollouts credit assignment SWE" would sharpen the novelty claim on the rollout-validation side. That is probably covered by a parallel researcher.
- None of the [S] items (2025–2026 preprints) were read in full, and they are not peer-reviewed.
