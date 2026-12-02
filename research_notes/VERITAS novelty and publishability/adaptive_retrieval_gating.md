# Prior art: runtime gating of context/retrieval via model internals or self-assessment, negative results, and model-dependence of context utility (relation to VERITAS)

Verification legend: [V] = existence and key claims checked in this session (arXiv abstract/HTML, ACL Anthology, PMLR, or search result naming the venue). [M] = bibliographic metadata from prior knowledge, arXiv id given, NOT re-fetched this session; the report writer should spot-check before citing numbers.

VERITAS recap (for relating): hidden-state probes at agent checkpoints predict whether an evidence item is *harmful* (lowers likelihood of the correct fix); compared against self-judge, SHERLOC-style verifier, MANIPLE-style features, AgentStop-style logprobs, length-only, random. All at chance (probe AUROC 0.553, CI [0.47, 0.64]; none significant after Holm). Cross-model item-value agreement (SWE-Lego-Qwen3-8B vs Qwen2.5-Coder-14B, same checkpoints): Spearman -0.12.

## Q1. Adaptive-retrieval gating methods (Probing-RAG, SeaKR, FLARE, DRAGIN, Self-RAG, Adaptive-RAG, CtrlA, ProbeRAG, etc.): what they predict, signals, how well

### Takeaway
Nearly all adaptive-RAG gating work predicts *query-level retrieval need* (will the model answer correctly without retrieval?) on open-domain QA, not *item-level harm of a specific piece of evidence* inside a multi-step coding-agent trajectory. Hidden-state gating exists (Probing-RAG, SeaKR, CtrlA, ProbeRAG) and is reported to work on QA, but the one large independent benchmark found many gating methods near chance on self-knowledge identification.

### Cited Findings
- [V] **Probing-RAG** — Ingeol Baek, Hwan Chang, Byeongjeong Kim, Jimin Lee, Hwanhee Lee. "Probing-RAG: Self-Probing to Guide Language Models in Selective Document Retrieval." Findings of NAACL 2025. arXiv:2410.13339. Trains a prober on intermediate-layer hidden states to decide whether a query needs (further) retrieval; reports outperforming prior adaptive methods on five open-domain QA datasets while reducing redundant retrieval. MUST-CITE (closest methodological precedent: hidden-state probe gating retrieval). — [arXiv](https://arxiv.org/abs/2410.13339)
- [V] **SeaKR** — Zijun Yao et al. "SeaKR: Self-aware Knowledge Retrieval for Adaptive Retrieval Augmented Generation." ACL 2025 (long). arXiv:2406.19215. Extracts "self-aware uncertainty" from internal states (FFN layer at last generated token, consistency across multiple generations); triggers retrieval when uncertainty is high and *re-ranks retrieved snippets by how much each reduces the model's uncertainty* — i.e., an item-level, internals-based utility signal. MUST-CITE (closest item-level analogue). — [arXiv](https://arxiv.org/abs/2406.19215); [ACL Anthology](https://aclanthology.org/2025.acl-long.1312)
- [V] **CtrlA** — Huanshuo Liu et al. "CtrlA: Adaptive Retrieval-Augmented Generation via Inherent Control." Findings of ACL 2025, pp. 12592–12618. arXiv:2405.18727 (v1 title "...via Probe-Guided Control"). Uses representation-engineering "honesty" and "confidence" directions; the confidence probe reads internal states to decide retrieval timing during generation. Argues verbalized/probability-based feedback is unreliable for retrieval decisions. — [arXiv](https://arxiv.org/abs/2405.18727); [ACL Anthology](https://aclanthology.org/2025.findings-acl.652)
- [V] **ProbeRAG** — Linfeng Gao, Qinggang Zhang, Baolong Bi, et al. "Beyond Black-Box Interventions: Latent Probing for Faithful Retrieval-Augmented Generation." arXiv:2510.12460 (v1 Oct 2025, v3 Apr 2026; comments list ACL 2026 Findings). Probes latent space for *knowledge conflict* between context and parametric knowledge; reports conflicting vs aligned states are linearly separable and that contextual noise raises representation entropy; then prunes context and modulates attention heads. Predicts conflict, not utility/harm of an item for a downstream objective. — [arXiv](https://arxiv.org/abs/2510.12460)
- [V] **Moskvoretskii et al.** — Viktor Moskvoretskii et al. (10 authors). "Adaptive Retrieval Without Self-Knowledge? Bringing Uncertainty Back Home." ACL 2025 (long), pp. 6355–6384. arXiv:2501.12835. Benchmarks 35 methods (8 adaptive RAG: IRCoT, Adaptive-RAG, FLARE, DRAGIN, 3 Rowen variants, SeaKR; plus 27 uncertainty-estimation methods) on 6 QA datasets with LLaMA-3.1-8B-Instruct; label = whether the model answers correctly without retrieval. MUST-CITE. — [arXiv HTML](https://arxiv.org/html/2501.12835v2); [ACL Anthology](https://aclanthology.org/2025.acl-long.319/)
  - Simple uncertainty baselines (e.g., Mean Entropy ROC-AUC 0.74 SQuAD, 0.70 HotpotQA) match or beat purpose-built adaptive-retrieval methods at much lower cost. — [arXiv HTML](https://arxiv.org/html/2501.12835v2)
  - SeaKR (internal states) strong on single-hop (ROC-AUC 0.77 SQuAD, 0.78 TriviaQA) but 0.37 on 2WikiMultiHopQA; internal-state (Mahalanobis-type) UE methods rank lower on ROC-AUC. — [arXiv HTML](https://arxiv.org/html/2501.12835v2)
  - Out-of-domain transfer: self-knowledge accuracy degrades, no positive transfer observed. — [arXiv HTML](https://arxiv.org/html/2501.12835v2)
- [V] **Repoformer** — Di Wu, Wasi Uddin Ahmad, Dejiao Zhang, Murali Krishna Ramanathan, Xiaofei Ma. "Repoformer: Selective Retrieval for Repository-Level Code Completion." ICML 2024 (PMLR 235:53270–53290), oral. arXiv:2403.10059. Code LM fine-tuned to self-assess whether retrieval will help; labels from contrasting output quality with vs without retrieval; abstains from "unnecessary or potentially detrimental" retrievals; up to 70% inference speedup without performance loss on RepoEval/CrossCodeEval/CrossCodeLongEval. MUST-CITE (code-domain self-triggered retrieval with with/without-context labels — very close to VERITAS's harm label, but query-level, single-step completion, and trained via fine-tuning rather than probing). — [PMLR](https://proceedings.mlr.press/v235/wu24a.html); [arXiv](https://arxiv.org/abs/2403.10059v2)
- [M] **FLARE** — Zhengbao Jiang et al. "Active Retrieval Augmented Generation." EMNLP 2023. arXiv:2305.06983. Triggers retrieval when any token in the tentative next sentence has low probability (logprob signal — the AgentStop-style family). — [arXiv](https://arxiv.org/abs/2305.06983)
- [M] **DRAGIN** — Weihang Su et al. "DRAGIN: Dynamic Retrieval Augmented Generation based on the Real-time Information Needs of LLMs." ACL 2024. arXiv:2403.10081. Token uncertainty + attention-based importance to decide when/what to retrieve. Moskvoretskii et al. report DRAGIN ROC-AUC 0.49 on MuSiQue (near chance) [V via that paper]. — [arXiv](https://arxiv.org/abs/2403.10081); [Moskvoretskii et al.](https://arxiv.org/html/2501.12835v2)
- [M] **Self-RAG** — Akari Asai, Zeqiu Wu, Yizhong Wang, Avirup Sil, Hannaneh Hajishirzi. "Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection." ICLR 2024. arXiv:2310.11511. Trained reflection tokens (Retrieve / IsRel / IsSup / IsUse) — the trained analogue of VERITAS's "self-judge" baseline. — [arXiv](https://arxiv.org/abs/2310.11511)
- [M] **Adaptive-RAG** — Soyeong Jeong et al. "Adaptive-RAG: Learning to Adapt Retrieval-Augmented LLMs through Question Complexity." NAACL 2024. arXiv:2403.14403. Small classifier of query complexity routes to no/single/multi-step retrieval (external feature classifier — analogous to VERITAS's MANIPLE-style feature model). Reported best of the adaptive methods on multi-hop self-knowledge ROC-AUC (0.71 2Wiki, 0.64 MuSiQue) in Moskvoretskii et al. [V]. — [arXiv](https://arxiv.org/abs/2403.14403); [Moskvoretskii et al.](https://arxiv.org/html/2501.12835v2)
- [V] Related "when to retrieve" self-knowledge work: "When Do LLMs Need Retrieval Augmentation? Mitigating LLMs' Overconfidence Helps Retrieval Augmentation" (arXiv:2402.11457) argues LLMs are overconfident about knowledge boundaries; "Exploring Knowledge Boundaries in Large Language Models for Retrieval Judgment" (arXiv:2411.06207) trains a Knowledge Boundary Model; an ACL 2025 Findings paper (2025.findings-acl.999) proposes DH-ICL for self-knowledge boundary assessment. (Authors not verified this session.) — [2402.11457](https://arxiv.org/abs/2402.11457); [2411.06207](https://arxiv.org/html/2411.06207v1); [ACL Findings 2025.999](https://preview.aclanthology.org/landing_page/2025.findings-acl.999.pdf)

### Inferences
- The VERITAS prediction target (item-level, signed harm to fix likelihood, at mid-trajectory agent checkpoints) differs from the dominant target (query-level "does the model already know the answer"). The query-level target is plausibly much easier because it is tied to the model's own confidence about its answer, which probes are known to decode; item-level harm requires anticipating the counterfactual effect of unseen-yet-to-be-integrated text. This is a reasoned explanation, not an established result.
- SeaKR's uncertainty-reduction reranking and CodeFilter's likelihood-impact labels (Q3/Q5) are the nearest item-level precedents; VERITAS should position against them explicitly.
- Positive results in Probing-RAG/SeaKR/CtrlA are author-reported on QA; the strongest independent evidence (Moskvoretskii) is that gating is fragile and often near-chance on harder (multi-hop) settings — consistent with VERITAS's null.

### Gaps
- Exact Probing-RAG numbers and layers not extracted (abstract page only).
- Self-RAG, FLARE, DRAGIN, Adaptive-RAG metadata not re-fetched this session ([M]).
- ProbeRAG benchmark numbers not extracted.

## Q2. Negative or mixed results for such gating (near-chance, no better than simple baselines)

### Takeaway
There is direct precedent: Moskvoretskii et al. (ACL 2025) found several adaptive-retrieval gates near random (ROC-AUC ~0.44–0.49) and that cheap uncertainty baselines match sophisticated methods; Orgad et al. found hidden-state error detectors fail to transfer across datasets. I found no prior paper reporting a pre-registered, Holm-corrected null for item-level context gating in coding agents — VERITAS's negative result appears new in that setting.

### Cited Findings
- [V] Moskvoretskii et al.: "most adaptive retrieval methods may lack the ability to accurately identify self-knowledge," with "near-zero correlation"; DRAGIN ROC-AUC 0.49 on MuSiQue (corr. -0.01), RowenCL 0.44 on NQ. — [arXiv HTML](https://arxiv.org/html/2501.12835v2)
- [V] Same paper: Never-RAG beats Always-RAG on MuSiQue (0.106 vs 0.100 In-Accuracy) — retrieval itself is not uniformly beneficial; oracle gating has large headroom (0.736 vs best UE 0.662 on TriviaQA). — [arXiv HTML](https://arxiv.org/html/2501.12835v2)
- [V] Orgad et al. "LLMs Know More Than They Show: On the Intrinsic Representation of LLM Hallucinations." ICLR 2025. arXiv:2410.02707 (Hadas Orgad, Michael Toker, Zorik Gekhman, Roi Reichart, Idan Szpektor, Hadas Kotek, Yonatan Belinkov). Hidden-state error detectors trained on one dataset fail to generalize to others ("truthfulness encoding is multifaceted rather than universal"). Relevant to VERITAS's small-sample, cross-task probe fragility. — [arXiv](https://arxiv.org/abs/2410.02707); [ICLR proceedings](https://proceedings.iclr.cc/paper_files/paper/2025/hash/a712d461e57201efe35d429a6f1731c1-Abstract-Conference.html)
- [V] CtrlA explicitly argues verbalized and probability-based retrieval feedback is unreliable (motivating internal probes). — [arXiv](https://arxiv.org/abs/2405.18727)
- [V] RetrievalQA / "When Do LLMs Need Retrieval Augmentation?" line: vanilla prompting is insufficient for reliable retrieval decisions; LLMs overconfident. — [arXiv 2402.11457](https://arxiv.org/abs/2402.11457)
- [M] Cuconasu et al. "The Power of Noise: Redefining Retrieval for RAG Systems." SIGIR 2024. arXiv:2401.14887. Related distractor passages hurt more than random ones; random documents can even help — shows relevance is a poor proxy for utility/harm. — [arXiv](https://arxiv.org/abs/2401.14887)

### Inferences
- VERITAS's self-judge-at-chance result is consistent with the prompting-is-unreliable literature; its logprob baseline at chance mirrors DRAGIN/FLARE-family weaknesses on hard settings.
- A reviewer may argue the null is underpowered (CI [0.47, 0.64] includes modest skill, e.g., 0.6 — similar to many QA gating AUROCs). Novelty claim should be "no evidence of usable item-level harm prediction at this scale," not "impossible."

### Gaps
- No found study reporting AUROC for *item-level* harm prediction with significance testing/multiple-comparison correction; absence after ~15 searches, not proof of absence.

## Q3. Hidden-state probing for knowledge/uncertainty — relevance

### Takeaway
Probing hidden states for correctness/uncertainty is well established (often AUROC 0.7–0.9 for answer correctness), including in coding agents as of 2026; this makes VERITAS's chance-level probe informative: the internals encode *own-output correctness* but apparently not *counterfactual evidence harm*.

### Cited Findings
- [M] Amos Azaria, Tom Mitchell. "The Internal State of an LLM Knows When It's Lying." Findings of EMNLP 2023. arXiv:2304.13734. Classifier (SAPLMA) on hidden activations predicts statement truthfulness. — [arXiv](https://arxiv.org/abs/2304.13734)
- [V] Jannik Kossen, Jiatong Han, Muhammed Razzak, Lisa Schut, Shreshth Malik, Yarin Gal. "Semantic Entropy Probes: Robust and Cheap Hallucination Detection in LLMs." arXiv:2406.15927 (2024). Linear probes on hidden states approximate semantic entropy from one generation; generalize better OOD than probes directly predicting accuracy. — [arXiv](https://arxiv.org/abs/2406.15927)
- [V] Orgad et al. ICLR 2025 (above): truthfulness signal concentrated at exact answer tokens; poor cross-dataset transfer. — [arXiv](https://arxiv.org/abs/2410.02707)
- [V] André Silva, Han Tu, Martin Monperrus. "Latent Programming Horizons in Coding Agents." arXiv:2607.05188 (July 2026). Logistic-regression probes on hidden states of open-weight models running mini-swe-agent on SWE-Bench-Verified/Pro decode whether code parses, passes tests, reduces failing tests, introduces regressions; predict future-edit outcomes above chance up to ~25 steps ahead; AUC up to 0.83 for correctness; transfer across benchmarks. Does not (per abstract) probe evidence/context utility. MUST-CITE (closest coding-agent probing work; directly contrasts with VERITAS's null on a different target). — [arXiv](https://arxiv.org/abs/2607.05188)
- [V] Lugoloobi et al. "LLMs Encode Their Failures: Predicting Success from Pre-Generation Activations." arXiv:2602.09924 (listed at ICLR 2026). Linear probes on pre-generation activations predict success on math and coding (incl. LiveCodeBench). — [arXiv HTML](https://arxiv.org/html/2602.09924); [ICLR 2026](https://iclr.cc/virtual/2026/10016701)

### Inferences
- Positive probing for *outcome correctness* in coding agents (Silva et al.) vs. VERITAS's null for *evidence harm* suggests the boundary is the target, not probe capacity — a useful framing for the paper's contribution. This is inference.

### Gaps
- Silva et al. model names and per-target AUROCs not extracted.

## Q4. LLM-as-judge for context relevance/utility failing to predict actual utility

### Takeaway
IR/RAG work separates relevance from utility and finds LLM utility judgments imperfect and self-selected passages not optimal for the model itself; this directly precedes VERITAS's self-judge baseline failing.

### Cited Findings
- [V] Hengran Zhang, Ruqing Zhang, Jiafeng Guo, Maarten de Rijke, Yixing Fan, Xueqi Cheng. "Are Large Language Models Good at Utility Judgments?" SIGIR 2024. arXiv:2403.19216. LLM utility judgments vary by model and scale and are position-sensitive; downstream QA ordering Ground-truth > Utility judgments > Relevance judgments > Dense retrieval > No evidence (summary-level, not fully verified). — [arXiv](https://arxiv.org/pdf/2403.19216)
- [V] Zhang et al. "LLM-Specific Utility" (below): with self-selected passages, "LLMs do not necessarily achieve their optimal RAG performance"; selection F1 only ~50–54 (Qwen3-8B 53.99 best; Llama3.1-8B 49.84); weaker models often do better with passages chosen by stronger LLMs; existing methods capture model-agnostic rather than LLM-specific utility. — [arXiv HTML v2](https://arxiv.org/html/2510.11358v2)
- [M] Cuconasu et al. SIGIR 2024 (Power of Noise): relevance-looking distractors are the most harmful — relevance judgments mis-predict harm. — [arXiv](https://arxiv.org/abs/2401.14887)

### Inferences
- VERITAS extends the "self-judgment ≠ utility" finding from QA passages to agent evidence items and to *harm* specifically.

### Gaps
- Did not find a paper quantifying self-judge AUROC for predicting harmful evidence in code tasks.

## Q5. Model-dependence of context/retrieval utility across LLMs; application to coding agents/APR

### Takeaway
Zhang et al. (2025/2026) is the key precedent: gold utility passages are LLM-specific and do not transfer across LLMs, with same-family models agreeing more. VERITAS's Spearman -0.12 between two Qwen-lineage coding models on identical checkpoints is a stronger (near-zero/negative) instance in the agentic coding setting. In code, Repoformer, CodeFilter and Gu et al. show retrieved context can harm; none (found) measure cross-model agreement of item utility in agents.

### Cited Findings
- [V] Hengran Zhang et al. "LLM-Specific Utility: A New Perspective for Retrieval-Augmented Generation" (v2 title "LLM-Specific Utility for Retrieval-Augmented Generation"). arXiv:2510.11358 (Oct 2025, rev. Jan 2026). Utility = accuracy improvement of target LLM with passage vs no evidence. "Each LLM performs best with its own utilitarian evidence, while evidence optimized for other LLMs is consistently suboptimal"; same-family (Qwen3) models transfer better than cross-family (Llama3.1-8B); only ~half of human-annotated gold passages appear in LLM-specific sets (NQ, MS MARCO-FQA). Models: Llama3.1-8B-Instruct, Qwen3-8B/14B/32B (v2; v1 used Qwen2 + Llama3.1-8B). Cross-model transfer numbers only in a figure (not quantified in text). MUST-CITE. — [arXiv HTML v2](https://arxiv.org/html/2510.11358v2)
- [V] Repoformer (ICML 2024): labels for helpful vs harmful retrieval defined by contrasting outputs with/without retrieval for a specific model — implicitly model-specific. — [PMLR](https://proceedings.mlr.press/v235/wu24a.html)
- [V] Yanzhou Li, Shangqing Liu, Kangjie Chen, Tianwei Zhang, Yang Liu. "Impact-driven Context Filtering For Cross-file Code Completion" (CodeFilter). arXiv:2508.05970 (Aug 2025; one search result says COLM 2025 — unconfirmed on arXiv page). Labels each retrieved cross-file chunk positive/neutral/negative via a likelihood-based impact metric (very close to VERITAS's harm label); finds only a small subset helps and some chunks degrade; claims the filter "generalizes across different models" — this partially contrasts with VERITAS's cross-model disagreement (their filter transfers; VERITAS's item values do not correlate). MUST-CITE. — [arXiv](https://arxiv.org/abs/2508.05970)
- [V] Gu et al. "What to Retrieve for Effective Retrieval-Augmented Code Generation? An Empirical Study and Beyond." arXiv:2503.20589; ICSE 2026 research track. Retrieved similar code introduces noise, degrading results by up to 15%; in-file context and API info help. — [arXiv](https://arxiv.org/abs/2503.20589v1); [ICSE 2026](https://conf.researchr.org/details/icse-2026/icse-2026-research-track/182/What-to-Retrieve-for-Effective-Retrieval-Augmented-Code-Generation-An-Empirical-Stud)
- [V] "When Retrieval Hurts Code Completion" arXiv:2605.14478 (May 2026): stale context biases models toward obsolete repository state (snippet-level only; authors not verified). — [arXiv](https://arxiv.org/html/2605.14478)
- [V] TRAJEVAL arXiv:2603.24631: behavioral trajectory features on SWE-bench Verified; recall rather than precision of context predicts success (snippet-level). — [arXiv PDF](https://arxiv.org/pdf/2603.24631)

### Inferences
- Novelty for VERITAS: (i) item-level signed harm target, (ii) mid-trajectory agent checkpoints on program repair, (iii) head-to-head of probe vs self-judge vs verifier vs feature vs logprob with multiplicity correction, (iv) cross-model item-value agreement in coding agents. Each component has precedent (Repoformer/CodeFilter for harm labels in code; Probing-RAG/SeaKR/CtrlA for internals-based gating; Zhang et al. 2025 for model-specific utility; Moskvoretskii for gating near chance), but I found no paper combining them for SWE-bench-style agents. Must-cite set: Probing-RAG, SeaKR, Moskvoretskii et al., Repoformer, CodeFilter, Zhang et al. LLM-Specific Utility, Silva et al. Latent Programming Horizons; strongly recommended: Self-RAG, FLARE, DRAGIN, Adaptive-RAG, CtrlA, ProbeRAG, Orgad et al., SEP, Zhang et al. SIGIR 2024, Power of Noise.
- VERITAS's cross-model result (Spearman -0.12) is a natural explanation for its null: if item value is model-specific and noisy, a generic "harm" signal is ill-defined, echoing Zhang et al. Caveat: VERITAS's two models differ in size, fine-tuning and generation (Qwen3 vs Qwen2.5), so disagreement could be noise in per-item value estimates rather than true model-specificity; a same-model split-half reliability check would distinguish these (recommendation, not a finding).

### Gaps
- No study found measuring cross-model rank agreement of per-item context value inside coding agents or APR; no numeric cross-model correlation reported in Zhang et al. text.
- SHERLOC, MANIPLE, AgentStop not researched here (out of scope / covered elsewhere).
