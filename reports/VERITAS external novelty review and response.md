# VERITAS: external novelty review, and what to do about it

Written 5 December 2026, against the arXiv draft `paper/arxiv/main.tex` (two-column version,
branch `v4-final-results`). The actions this review triggers are in
`VERITAS v4 fix plan for A-star submission.md`, section 13.

**Source.** An AI-generated literature assessment of the arXiv draft, pasted into the session on
5 December 2026. Its citations of other papers (Bridge Evidence, ContextBench, Agent Retrieval Bench,
CodeFilter, Agentic-R, the AGENTS.md studies) were **not opened** in this session. Treat every
number it quotes from another paper as unverified until you have read that paper.

---

## 1. The review (condensed, wording kept)

**Verdict:** "low methodological novelty, high diagnostic value." The paper is a preregistered
validity audit, not a new method. It takes gold-likelihood context utility, which the draft itself
says it does not claim as new, and tests whether it means anything inside a multi-turn coding-agent
trajectory. Its contribution is a negative result plus a reusable validity protocol.

**Novelty by component**

| Component | Status | Prior art named |
|---|---|---|
| Likelihood-based context utility (CXMI, pointwise usable information) | Not new; disclaimed in the draft | Fernandes et al.; Ethayarajh et al. |
| Using it to label or filter code context | Not new; applied to a new unit | CodeFilter, RepoShapley, RLCoder, REPLUG, Atlas |
| Proxy vs causal utility gap in agents | Partly anticipated | Bridge Evidence (ρ = −0.026 over 23,322 observations, multi-step agentic search) |
| Branching as an instrument | Not new | Forkable environments, counterfactual replay |
| Item- and checkpoint-level audit of the label inside a coding agent, with placebo and re-render controls | **Genuinely new** | – |

**What it credits**
- The advance over Bridge Evidence is **diagnostic**: Bridge Evidence reports the gap; this paper
  asks *why* and decomposes it into reliability, placebo and actor components.
- Bridge Evidence concedes that causal utility is a property of the agent, not the document. This
  paper turns that into a measured result (agent vs its own base model, ρ = 0.13).
- The durable artefact is the seven-check protocol and the released testbed. Checks 1–4 need only
  forward passes on frozen states.
- Failed hypotheses are reported in full.

**Where it says the contribution is thinner than it looks**
1. The branch result is a bounded null (90% CI within ±0.3), not proof of no effect.
2. At 28 of 30 validated checkpoints no gold-patch file had been edited yet, so the criterion test
   covers early-trajectory evidence only.
3. 89% of items are model opinions (localizations and plans), not observed runtime evidence.
4. The harm rate was unstable across runs (57.1% vs 21.7%).

**Related work it adds** (all unverified): ContextBench (agents trade precision for recall; much
retrieved context unused); Agent Retrieval Bench (Qin et al. 2026; agents never touch a gold file on
27–35% of samples); Liu et al. 2026 (long-horizon search agents: retrieval vs utilization gaps);
AGENTS.md ablations (Khatri et al. 2026; Gloaguen et al. 2026; effects bounded to ≤10–15 points);
CodeFilter (15% of retrieved chunks help, 5.6% degrade); Agentic-R (Liu et al. 2026; retrievers
trained on generation likelihood).

---

## 2. Assessment of the review

| Point | Agree? | Why |
|---|---|---|
| Estimator not new | **Yes** | The draft says so (Section 2). Do not try to argue otherwise. |
| Branching not new | **Yes** | The draft calls it an instrument. |
| Proxy–causal gap partly anticipated | **Yes** | Bridge Evidence is the closest prior work and must be positioned in the introduction, not only in related work. |
| "Low methodological novelty" | **Fair today; fixable** | Every methodological piece is borrowed, and the decomposition that would explain the gap (C1) has not been run yet. Right now the "why" is argued from separate correlations, not measured. Section 3 shows that the problem goes deeper than novelty, and how to fix it with measurements on the existing checkpoints. |
| Bounded null | **Yes** | Already stated. C4 (attenuation ceiling) sizes it. |
| Early checkpoints only | **Yes** | Already stated. C8 quantifies it; M3 fixes it. |
| 89% model opinions | **Yes** | Already stated. C6 reports the observed stratum; M4 fixes it. |
| Harm rate "unstable across runs" | **Partly** | The two runs differ in harness, precision, engine, reference set and checkpoints, and share no items, so 57.1% vs 21.7% is confounded rather than evidence of instability. C3 and G2 separate the confounds. The draft should keep saying "differed", not "unstable". |
| Durable contribution = protocol + testbed | **Yes, but not enough** | The protocol as it stands cannot tell a content-blind label from content-poor evidence (section 3, P1). It needs a positive control to be a protocol others can trust. |

**Bottom line.** The review is accurate. A workshop will accept a well-executed diagnostic
paper. A main track will ask "what can I *do* with this?", and the draft does not yet answer that.

---

## 3. Making the contribution genuine: what deeper analysis shows

Working the review through against the data turns up four problems that are more serious than
"low novelty". Fixing them is also what makes the contribution genuinely methodological. Full
specifications are in the fix plan, §13.

**P1. The headline claim has an untested rival.**
- "A placebo scores as high as the real item" fits two explanations:
  - a **content-blind** label;
  - **content-poor** evidence. 89% of items are the agent's own plans and localizations, which may
    be generic.
- Nothing in the current data separates the two.
- **Fix: N2, a gold-location ladder.** Cards in F5 format carry the gold file + symbol (L3), the
  gold file only (L2), a plausible wrong file (L1), or the existing placebo (L0). They are scored by
  forward passes only.
  - A monotone gradient → the label sees content, and real evidence carries little of it.
  - No gradient → the label is content-blind.
  - Either answer is a stronger paper than today's.

**P2. The planned decomposition (C1) cannot identify content.**
- Its "content" term also contains how this particular card is rendered (content × format).
- The existing numbers are worrying: agreement with the placebo (0.56) is at least as high as
  agreement with the re-formatted original (0.54).
- By the reliability formula for difference scores, a placebo-adjusted value has reliability:
  - about **0** under format changes;
  - about **0.57** when the format is held fixed (illustrative, equal variances).
- In other words, the content signal may exist only while the card format is frozen.
- **Fix: N1, a placebo × format generalizability study** (a small multitrait–multimethod design).
  It adds two extra scoring passes: the placebo rendered in the alternative format, and a second
  placebo draw. Together they identify format-invariant content.

**P3. The preregistered threshold may have been unreachable.**
- If only content predicts behaviour, the best observable correlation is √(content share × outcome
  reliability).
- With a content share ≤ 0.25 and an outcome reliability of 0.15–0.3, that is 0.19–0.27, below
  the 0.3 that H2 required.
- **Fix: N5, a "gap budget" waterfall.** It shows where the correlation is lost (outcome noise,
  label composition, actor transfer). That is the quantitative *why* Bridge Evidence does not give.

**P4. The branch test may have compared indistinguishable items, with an instrument never shown to
work.**
- Most checkpoints carry only a localization and a plan, and their value gap is usually inside
  the noise floor.
- **Fix N4a:** audit the 30 validated checkpoints. This is one hour of CPU.
- **Fix N3:** add GOLD-HINT and WRONG-HINT branch arms (120 branches) to show whether the branch
  instrument can detect a known-strong effect at all.

**Also:**
- **N4:** a placebo-adjusted label, related to content-free calibration (*Calibrate Before Use*,
  *Surface Form Competition*). Test which component of the label, if any, predicts branch outcomes,
  and whether a base-model label transfers to the agent's behaviour.
- **N6:** package the checks as one function that emits a "label validity card".

**After N1–N5 the contribution reads:**

> a generalizability study and known-groups validation of a context-utility label, a criterion test
> with an instrument-sensitivity control, and a quantitative account of why the label fails.

These are methods that do not exist for context-utility labels. The negative result stays, but it is
no longer the only thing the paper offers.

**Cost.** About 2–3 GPU-days on the existing checkpoints, plus about a week of coding, before
1 February 2027. Commit a dated preregistration addendum before running any of it.

---

## 4. What not to do

- Do not claim the estimator, the Shapley attribution or branching as contributions.
- Do not call the harm-rate difference "instability" without C3 and G2.
- Do not cite the review's related-work numbers without opening the papers.
- Do not add a new evidence-selection *system*. That would be a different paper, and it would
  reopen the preregistration.
