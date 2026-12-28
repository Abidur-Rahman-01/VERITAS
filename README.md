# VERITAS

**Actor-relative evidence value for coding-agent harnesses.** VERITAS measures how much each
piece of harness evidence (test failures, tracebacks, contrast pairs, runtime values, localization
findings, plans, rubrics) helps or hurts a *specific* repair agent at a *specific* state. It
predicts that value from the agent's own hidden states and uses the prediction to decide what to
deliver. The research design, literature review and analysis plan are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

> **Start here.** The experiment to run now is **TCAV** (ICML 2027 main track). Its complete
> runbook is the section [TCAV: end-to-end runbook](#tcav-end-to-end-runbook) near the end of
> this file. It is self-contained: it takes a fresh Ubuntu machine with an NVIDIA GPU to every
> result and the paper's numbers, and lists every prerequisite, model, dataset and image with its
> link and pinned revision. Follow it top to bottom (T0 → T15), running every command from the
> repository root. Do **not** run §1–§13 for TCAV. **TCAV does not use Docker**: it runs on one Linux
> server, as a normal user, with Podman (T0b). The Docker commands in §1–§13 belong to the old study.
>
> Sections §0–§13 and S1–S12 below document the original VERITAS v1 study (SWE-rebench-V2,
> `configs/study.yaml`, `veritas serve`). They are kept as the record of that study. TCAV builds
> on the later **v4** study (SWE-bench Lite, `configs/swe_bench_lite_v4.yaml`, vLLM), whose run
> record is `docs/STUDY_3DAY.md` §16 and whose rebuild is TCAV step T2b.

This README has three parts:
- **VERITAS v1 experimental setup (S1–S12)** and **v1 runbook (§0–§13):** the original study.
- **TCAV: end-to-end runbook (T0–T15):** the experiment to run.
- **Rules the code enforces** and the **code map**.

---

## 0. What the experiment uses

Everything is downloaded from public sources at pinned commits, so every machine gets
byte-identical inputs.

| Input | Source (Hugging Face / Docker Hub) | Pinned revision | Licence |
|---|---|---|---|
| Task dataset | `nebius/SWE-rebench-V2`, split `train`, Python tasks only | `d7608f017a29ab256400ad4b73d5248d97204966` | CC-BY-4.0 (per-repository licences apply) |
| Actor 1 | `Lego-X/SWE-Lego-Qwen3-8B` | `00f37992485b78e9579a2674161d512781aee21e` | Apache-2.0 |
| Actor 2 (optional, RQ5) | `Qwen/Qwen3-Coder-30B-A3B-Instruct` | `b2cff646eb4bb1d68355c01b18ae02e7cf42d120` | Apache-2.0 |
| Actor 1 training tasks (excluded) | `Lego-X/SWE-Lego-Real-Data`, `Lego-X/SWE-Lego-Synthetic-Data` | `879c96b…`, `3e74554…` (full hashes in `configs/study.yaml`) | — |
| Task environments | `docker.io/swerebenchv2/*`, one image per task | named in the dataset | — |

**Why this dataset.** Tasks must be newer than the actor's training data, or the gold patch may
be memorized and the measurements inflated. SWE-Lego was fine-tuned on SWE-rebench tasks created
up to 2025-04-30. In the older SWE-rebench (V1) snapshot, 273 of the 307 tasks that pass the
other filters are SWE-Lego training tasks. SWE-rebench-V2 has Python tasks from after that date,
so the study uses V2 tasks created on or after **2025-05-01**. It also removes every SWE-Lego
training id explicitly.

**Task filters** (`configs/study.yaml`, `data:`):
- Python;
- created on or after 2025-05-01;
- a pre-built image;
- a pytest log parser;
- at least one FAIL_TO_PASS test;
- 1 to 3 changed source files.

These leave **193 tasks in 115 repositories** (measured). Expect roughly 40% to survive gold
validation and the difficulty screen. That is enough for RQ1–RQ3, but RQ4 (the gating
experiment) can only be reported as an estimate with confidence intervals; see
[Limitations](#13-known-limitations).

---

## Experimental setup

This section specifies the whole experiment: what is measured, on what, with which treatments,
how it is scored and how it is tested. Each item names the config field that sets it
(`configs/study.yaml`) and the phase that runs it (§8). The rationale and the literature behind
each choice are in docs/ARCHITECTURE.md §1–§8.

### S1. Research questions and hypotheses

| RQ | Question | Hypothesis (decision rule) | Answered by |
|---|---|---|---|
| RQ1 Measurement | How is evidence value distributed across items, and does it depend on the actor? | **H1a** ≥ 30% of fresh, correct evidence items have AEV ≤ 0. **H1b** set value is non-monotone in the number of families. **H1c** cross-actor Spearman ρ of item AEV < 0.6 | `label` → `analyze` (RQ1) |
| RQ2 Validity | Does the cheap likelihood estimator agree with real rollouts? | **H2** Spearman ρ(AEV_LL, AEV_RO) ≥ 0.3, and the top item beats the bottom item in paired resolution. **Go/no-go:** ρ < 0.2 → rollout-only labels (docs §3) | `validate` → `analyze` (RQ2) |
| RQ3 Prediction | Can value be predicted at runtime without reference data? | **H3** hidden-state + item + state features beat item-only and log-probability-only predictors on repository-held-out AUROC | `train` (RQ3 table) |
| RQ4 Control | Does gating delivery on predicted value improve repair at matched budget? | **H4** GATE beats ALL on resolved-per-credit and recovery, with regressions non-inferior (2-point margin) | `parents` + `confirm` → `analyze` (RQ4) |
| RQ5 Generalization | Is evidence value actor-specific? | Cross-actor label correlation (H1c) | second actor (§9) + `cross-label` |

### S2. Units of analysis

| Unit | Definition |
|---|---|
| Task | One SWE-rebench-V2 issue with its image, gold patch, hidden test patch and FAIL_TO_PASS / PASS_TO_PASS tests |
| Rollout | One seeded agent attempt on a task, graded by the hidden tests |
| Checkpoint | A state inside a rollout where the agent's patch has changed (new tree hash, not the base tree); at most `agent.max_checkpoints` = 3 per rollout. Evidence is produced and delivered only here |
| Evidence item | One rendered finding of one family (S5), valid only for the exact tree and environment hash it was produced on |
| Block (RQ4) | One confirmation task × one seed: a common parent checkpoint branched into every arm |

### S3. Tasks, filters and split

- **Dataset:** `nebius/SWE-rebench-V2@d7608f0` (§0). The Python tasks used were created on or
  after 2025-05-01, which is after actor 1's training data. Actor 1's training ids are also
  removed explicitly (`data.exclude_hf_datasets`).
- **Eligibility:**
  - pytest log parser;
  - at least one FAIL_TO_PASS test;
  - 1–3 changed non-test source files (`data.max_patch_files`).

  This gives **193 tasks in 115 repositories**.
- **Gold validation (`validate-gold`):** every gold patch is applied and graded in its image.
  Tasks whose gold patch does not resolve are dropped.
- **Difficulty screen (`screen`, ZPD filter):**
  - the bare actor (no evidence) makes 4 attempts per task, seeds `screen.seeds` = 0–3;
  - only tasks it solves 1–3 times are kept;
  - this removes tasks that are always or never solved, which carry no paired signal.
- **Split (`split`):**
  - whole repositories are assigned to train / dev / confirm in the proportions 45 / 10 / 45%;
  - the assignment uses a salted hash and balances task counts;
  - no repository appears in two splits;
  - confirmation repositories never contribute labels, features or tuning.

### S4. Actors and agent harness

| Setting | Value (config field) |
|---|---|
| Actor 1 | SWE-Lego-Qwen3-8B, bf16, SDPA attention, context 24,576 tokens (`server.*`); thinking disabled |
| Actor 2 | Qwen3-Coder-30B-A3B-Instruct, 4-bit NF4 (bitsandbytes), context 16,384 |
| Serving | One process on one GPU serves generation, teacher-forced scoring and hidden states from the same weights and precision (`veritas serve`) |
| Sampling | temperature 0.7, top-p 0.95, ≤ 1,024 new tokens per turn; seed = rollout seed × 100003 + step (`backend.*`) |
| Tools | `execute_bash`, `str_replace_editor` (view / create / str_replace / insert), `finish`; one tool call per turn |
| Limits | 40 steps, 2,400 s wall, 400 credits, observations truncated to 6,000 chars; 3 consecutive unparseable turns end the run (`agent.*`) |
| Workspace | One Docker container per rollout or branch, `--network none`, 8 GB RAM, 2 CPUs, git history replaced by a single base commit (hack-free) |
| Credits | 0.002 per token + 0.05 per sandbox second, covering the agent, the producers and the gate (`cost.*`) |
| Grading | The final diff is applied to a fresh container with the hidden test patch, then FAIL_TO_PASS and PASS_TO_PASS are run with pytest. Resolved = all pass. Infrastructure failures are graded *unknown* and excluded from every rate |

### S5. Evidence families (the shared catalog for every arm)

At each checkpoint the producers first run the related tests (`pytest -rA`). They then emit at
most `evidence.max_items_per_family` = 2 items per family, each truncated to 1,500 characters:

| Family | Content | Basis |
|---|---|---|
| F1 failing-check | Which tests fail or error on the current tree | observed |
| F2 traceback | Last frames and error message of a failure | observed |
| F3 contrast-pair | A failing test next to the nearest passing test | observed |
| F4 runtime-state | Local variable values on the failing path (`--showlocals`) | observed |
| F5 localization | Suspected location, produced by the resident actor (temperature 0, JSON) | model opinion |
| F6 plan | Suggested next steps, produced by the resident actor | model opinion |
| F7 rubric | Repository-grounded acceptance criteria, produced by the resident actor | model opinion |

- **Packet:** the delivered items are rendered by one common renderer into a single user
  message, capped at `evidence.packet_token_cap` = 1,500 tokens as counted by the actor's
  tokenizer. When nothing is delivered, a fixed neutral packet is sent instead, so every arm gets
  a message.
- **Validity:** an item is valid only while the tree hash and environment hash it was produced on
  are unchanged.
- **Cost:** producer cost is charged identically in every arm.

### S6. Measurement: actor-relative evidence value

- **AEV_LL (dense label, `label`):**
  `AEV_LL(S) = max_{r ∈ R} [log p(r | h ⊕ packet(S)) − log p(r | h ⊕ neutral)] / |r|`.
  - `h` is the conversation at the checkpoint.
  - `R` is the reference set: the gold patch plus every hidden-test-passing patch from any
    rollout on the task (`label.reference_set: all_passing`).
  - Each reference is rendered as the edit actions the actor itself would type
    (`label.reference_format: edit`) and normalised per token.
  - It is computed for every subset of the available families (up to 2⁷ = 128), for each single
    item, and for each item left out.
- **Attribution (per checkpoint):**
  - exact Shapley value of each family;
  - interaction = AEV(all) − Σ AEV(single family);
  - *non-monotone* = the best subset is a strict subset of the available families.
- **Bug discrimination (`bsg/`):** each observed check is replayed on the buggy and on the gold
  checkout to label whether it distinguishes the bug.
- **AEV_RO (causal check, `validate`):**
  - the sample is 150 checkpoints (`validate.n_checkpoints`), stratified into 5 quintiles of
    top-item AEV_LL;
  - each is restored from its snapshot (the tree hash must match);
  - it is continued under four arms: NONE, TOP item, BOTTOM item and ALL;
  - each arm runs 3 seeds (`validate.seeds_per_arm`);
  - AEV_RO = resolve rate under the arm − resolve rate under NONE.

### S7. Predictors (runtime-legal)

- **Features, only what a deployed harness can compute:**

  | Group | Content |
  |---|---|
  | `item` | family (one-hot), observed vs. opinion, rendered tokens, severity, number of tests, whether it touches a file in the current diff, observed-output size, whether it names a location |
  | `state` | checkpoint index, step, remaining credits, history length, number of items, diff size |
  | `logprob` | mean and minimum token log-probabilities and entropy of the actor's recent turns |
  | `hidden` | the change in the actor's final-token hidden state at layers L/4, L/2 and 3L/4 when the item is added to the prompt |

- **Feature sets compared:** `item`, `logprob`, `hidden`, `full`, `full_no_state`, `no_hidden`
  and `item_state`.
- **Models:**
  - logistic regression;
  - a 2-layer MLP;
  - gradient-boosted trees;
  - PCA is applied first when there are more than 512 features.
- **Target:** sign(AEV_single > 0), using `probe.positive_threshold` = 0. A paired regressor
  predicts magnitude.
- **Validation:** 5-fold cross-validation grouped by repository on train + dev, followed by
  isotonic calibration.
- **Metrics:** AUROC, AUPRC, Spearman, within-checkpoint pairwise accuracy and calibrated ECE.
- **Baselines:**
  - shuffled labels (expected AUROC ≈ 0.5);
  - task difficulty only (screen pass rate).
- **Frozen artifacts:**
  - GATE uses logistic regression on `full`;
  - MANIPLE uses GBT on `item_state`;
  - LinUCB is trained offline on the labelled subset values, then frozen.

  Each artifact's SHA-256 is recorded in `train/report.json` and checked before use.

### S8. Treatments (arms) for RQ4

- **Parents (`parents`):** for every confirmation task and each seed in `confirm.seeds`
  (20, 21, 22), the actor runs with the NONE harness until its first checkpoint. That checkpoint
  is snapshotted and its patch is graded privately.
- **Branches (`confirm`):** every arm restarts from the same snapshot with:
  - the same evidence items, produced once at that checkpoint;
  - the same renderer and token cap;
  - the same remaining budget;
  - the same seed.
- **Blocks without a checkpoint:** if a parent never reaches a checkpoint, no treatment is
  possible. Every arm then takes the parent's outcome.

| Arm | Delivery rule | Role |
|---|---|---|
| NONE | Neutral packet (checks still run and are charged) | Lower anchor |
| RESAMPLE | A fresh attempt from the clean checkout under the NONE harness, full budget | Resampling vs. feedback |
| ALL | Every valid item in canonical family order, capped | Deliver-everything default (primary comparator) |
| FIX | F1 + F2 only | Fixed actionable template |
| MANIPLE | Items the GBT (no hidden states) predicts as positive | Strongest prior selector |
| QUALITY | Observed families always; F5–F7 only if a patch-free verifier (the actor) scores them ≥ 0.6 | Quality-gate baseline |
| LINUCB | One of five family groups (none; F1+F2; F3+F4; F5–F7; all) chosen by the frozen LinUCB from state, confidence and per-family item counts | Bandit baseline |
| **GATE** | Items in order of predicted value, kept while value − λ·(items of the same family already chosen) > τ (τ = 0). Delivers nothing if no item passes | **Proposed** |
| ORACLE | Best family subset by AEV_LL (uses reference fixes) | Upper bound, not deployable |
| RANDOM_SAME_SIZE | As many items as GATE delivers, chosen at random | Which items vs. how many |
| SHUFFLED | Same families and format as ALL, but items from another task | Format / length / "any hint" control |

### S9. Outcomes and metrics

| Level | Metric | Definition |
|---|---|---|
| Block | Resolved rate | Resolved ÷ graded (unknown excluded) |
| Block | Recovery | Resolved rate on blocks whose parent was wrong |
| Block | Regression | Unresolved rate on blocks whose parent was right (guardrail) |
| Block | Resolved per credit | Resolved ÷ credits of the whole attempt (the parent's share is identical across branched arms) |
| Item | Harm rate | Share of items with AEV ≤ 0 |
| Checkpoint | Shapley, interaction, non-monotone share | S6 |
| Item | ρ(AEV_LL, AEV_RO), top − bottom resolution | S6 |
| Item | AUROC, AUPRC, Spearman, pairwise accuracy, ECE | S7 |
| Run | Tokens, steps, wall time, GPU energy (Wh, sampled from `nvidia-smi`) | recorded per rollout in the phase `.jsonl` files |

### S10. Statistical analysis (fixed before confirmation)

- **Paired contrasts:**
  - exact McNemar test on the discordant blocks;
  - paired risk difference with a 95% bootstrap CI that resamples repositories, with 5,000
    resamples (`confirm.bootstrap_samples`).
- **Primary contrast:** GATE − ALL, on all blocks, the recovery cohort and the regression cohort.
  - Regression is non-inferior if the CI's bound stays within 2 points (`confirm.regression_margin`).
  - Resolved-per-credit uses a repository-clustered ratio CI.
- **Secondary contrasts:** GATE − FIX, GATE − MANIPLE, GATE − QUALITY and GATE − RESAMPLE, with
  Holm correction.
- **RQ1–RQ3:** reported as estimates with repository-clustered bootstrap CIs, not significance
  tests.
- **Power:** the report gives the number of pairs a decisive McNemar test would need at the
  observed discordance (`pairs_needed`). With ≈ 105 blocks, a 12-point difference is detectable
  at 20% discordance, so RQ4 is an estimation result (§13).
- **Preregistration:** the config, split and trained artifacts (with their hashes) are committed
  before `parents` runs (§8, step 9).

### S11. Ablations: what runs and what does not

docs/ARCHITECTURE.md §8 lists 26 ablations. Status in this code base:

| ID | Ablation | Status |
|---|---|---|
| R1, R2, R4, R5 | item-only, log-probability-only, full and full-without-state predictors | **Automated** in `train` (feature sets in the RQ3 table) |
| R3 | hidden states only | **Automated** for the three layers together (`hidden`). Per-layer: not automated |
| R7 | logistic vs. MLP vs. GBT | **Automated** in `train` |
| R8 | shuffled labels; difficulty-only | **Automated** in `train` (baselines) |
| G1 | GATE vs. random same size | **Automated** as the RANDOM_SAME_SIZE arm |
| G3 | shuffled evidence | **Automated** as the SHUFFLED arm |
| G5 | τ ∈ {−0.05, 0, 0.05} | **Automated** offline (out-of-fold) in `train/report.json` → `tau_sensitivity` |
| E4 | prefix-KV reuse equals full recompute | **Automated** as a test (`tests/test_hfserver.py`); no runtime audit on the real actor |
| E1, E2, E3 | gold-only reference set; summed log-probability; unified-diff references | **Config options** (`label.reference_set`, `label.normalize_per_token`, `label.reference_format`). Each needs its own `study_id`, so it re-runs the whole pipeline. Not automated as within-run variants |
| E5 | k = 2 / 4 / 8 AEV_RO seeds | Only k = `validate.seeds_per_arm` (3). Not automated |
| E6 | pre- vs. post-cutoff contamination audit | **Not implemented** |
| R6 | Δ-state vs. absolute state | **Not implemented** (Δ-state only) |
| R9 | actor self-judge baseline | **Not implemented** |
| R10 | predictor trained on one actor, tested on the other | **Not implemented**. H1c compares labels, not predictors |
| G2, G4, G6–G10 | no-threshold ordering, length-matched padding, no redundancy penalty, no abstention, timing, observed-only families, leave-one-family-out | **Not implemented** as arms |
| — | mixed-effects robustness model; NDCG@k; uptake | **Not implemented** |

The paper should report only the automated rows, unless the missing ones are added. See
[Known limitations](#13-known-limitations).

### S12. Design-to-command map

| Design element | Phase (§8) | Seeds | Main output |
|---|---|---|---|
| Gold validation | `validate-gold` | — | `gold.jsonl` |
| Difficulty screen | `screen` | 0–3 | `screen.jsonl`, `traces/` |
| Repository split | `split` | — | `split.json` |
| Neutral-harness rollouts + evidence at checkpoints | `collect` | 10–12 | `checkpoints/` |
| AEV_LL, Shapley, BSG, features | `label` | — | `labels/`, `features/`, `bsg/` |
| AEV_RO | `validate` | 1000 + | `validate.jsonl` |
| Predictors, baselines, frozen policies | `train` | — | `train/report.json`, `artifacts/` |
| Preregistration | git commit | — | — |
| Common parents | `parents` | 20–22 | `parents/` |
| Arms | `confirm` | 20–22 | `confirm.jsonl` |
| RQ1–RQ4 report | `analyze` | — | `analysis/report.md`, `report.json` |
| Cross-actor (H1c) | `cross-label` + `analyze --other` | — | RQ1 section of actor 2's report |

---

## 1. Machine requirements

| | Required | Notes |
|---|---|---|
| GPU | One NVIDIA GPU with 24 GB (RTX 3090/4090, A5000, L4…) | Only the model server uses it; task containers run on the CPU |
| RAM | 64 GB | |
| Disk | ≥ 600 GB free (SSD) | ~0.3 TB task images, 16 GB actor 1 (+61 GB actor 2), 3 GB dataset, checkpoint snapshots |
| OS | Ubuntu 22.04/24.04 (or WSL2 with the NVIDIA WSL driver) | Task images are x86-64 |
| Network | Needed for downloads and image pulls | Task containers themselves run with `--network none` |
| Accounts | Free Docker Hub account (recommended) | Anonymous Docker Hub pulls are rate-limited; ~200 images are needed |

macOS works for development, tests and analysis only (no CUDA; x86 images).

## 2. Install system software (once per machine)

1. **NVIDIA driver.** `nvidia-smi` must list the GPU. On WSL2, install the Windows NVIDIA driver;
   do not install a Linux driver inside WSL.
2. **Docker Engine.**
   ```bash
   curl -fsSL https://get.docker.com | sh
   sudo usermod -aG docker "$USER"     # then log out and back in
   docker run --rm hello-world         # must work without sudo
   docker login                        # raises the Docker Hub pull limit
   ```
   The NVIDIA container toolkit is **not** needed: containers never use the GPU.
3. **git** and **uv**:
   ```bash
   sudo apt-get install -y git
   curl -LsSf https://astral.sh/uv/install.sh | sh    # then open a new shell
   ```

## 3. Install VERITAS and run the tests

The GPU machine needs the current code. On the development machine, commit and push it first
(`git push`). Then, on the GPU machine:

```bash
git clone https://github.com/Abidur-Rahman-01/VERITAS.git veritas && cd veritas
git log -1 --oneline        # must show the commit you just pushed
uv sync --extra dev --extra gpu --extra data
uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # must print True
uv run ruff check .
uv run pytest -q
```

- **Expected test result:** `130 passed, 1 skipped` (the skipped test needs
  `data/raw/swe_bench_lite.jsonl`; after `uv run veritas fetch-data --config configs/swe_bench_lite.yaml`
  it runs too). The TCAV tests alone (`uv run pytest -q tests/tcav`): `55 passed`.
- **Lint:** `ruff check .` reports 15 findings, all in v4 files (`configs/openhands053/`,
  `backend.py`, `extended.py`, `probe.py`, two v4 tests). They are known, do not affect results,
  and are left unchanged so the v4 code stays as it produced the paper. The TCAV code must be clean:
  `uv run ruff check src/veritas/tcav tests/tcav` prints `All checks passed!`.
- **What the tests cover:** the end-to-end pipeline on real git repositories with a scripted
  model, plus the model server on a tiny real Qwen model. The tiny model's checkpoint is
  downloaded the first time; offline, those 4 tests are skipped.
- **If `cuda.is_available()` prints `False`:** the installed torch does not match your driver. Install a CUDA build
  that matches the driver (`nvidia-smi` shows the CUDA version) from pytorch.org, e.g.
  `uv pip install torch --index-url https://download.pytorch.org/whl/cu126`. Then check again.
- **Extras:** `--extra gpu` adds torch, transformers, accelerate and, on Linux, bitsandbytes
  (needed for actor 2). `--extra data` adds the Hugging Face downloader. Pass all three extras
  to every `uv sync`, because `uv sync` removes packages it was not asked for.

## 4. Download the dataset

```bash
uv run veritas fetch-data --config configs/study.yaml
```

It takes 5–15 minutes and writes:

| File | Content | Check |
|---|---|---|
| `data/raw/swe_rebench_v2.jsonl` | All 32,079 SWE-rebench-V2 rows (2.6 GB) | — |
| `data/raw/swe_rebench_v2.manifest.json` | Repo, revision, row count, SHA-256 | `"rows": 32079`, `"sha256": "8e7864a8e7e7cd9d6521208cbe9af4f189a8094079c82b794dbbd35c746e12d8"` |
| `data/raw/exclude_swelego_ids.txt` | SWE-Lego training ids | 29,507 lines |

Re-running skips the download if the manifest matches. Use `--force` to download again.
Transient Hugging Face timeouts are retried automatically.

## 5. Download the actor model

```bash
sudo mkdir -p /models && sudo chown "$USER" /models
uv run hf download Lego-X/SWE-Lego-Qwen3-8B --revision 00f37992485b78e9579a2674161d512781aee21e \
    --local-dir /models/SWE-Lego-Qwen3-8B
```

The download is about 16 GB. If you put the model elsewhere, change `server.model_path` in
`configs/study.yaml` and `configs/smoke.yaml` *before* the first phase. A run directory refuses a
changed config.

## 6. Build the task list and pull the images

```bash
uv run veritas prepare --config configs/study.yaml
```

Expected output: `"eligible": 193`, plus these exclusion counts:
- `"before_cutoff": 31004`
- `"not_python": 766`
- `"too_many_files": 116`

It writes `runs/actor1-swelego8b-v1/tasks.jsonl`. Then pull every task image:

```bash
uv run python -c "import json; print('\n'.join(sorted({json.loads(l)['image'] for l in open('runs/actor1-swelego8b-v1/tasks.jsonl')})))" > images.txt
wc -l images.txt                          # one image per task
xargs -n1 -P4 docker pull < images.txt    # re-run until every pull succeeds
```

## 7. Start the model server and run the smoke test

**Terminal 1** (keep it running for every GPU phase):

```bash
uv run veritas serve --config configs/study.yaml
```

The model takes 1–3 minutes to load. **Terminal 2:**

```bash
curl -s localhost:8765/info
```

The reply must show:
- `"model": "/models/SWE-Lego-Qwen3-8B"`;
- `"n_layers": 36`;
- `"feature_layers": [9, 18, 27]`;
- `"max_context_tokens": 24576`.

**Smoke test.** This runs the real Docker and GPU path on 5 tasks before anything long starts.
`configs/smoke.yaml` is the main config with only the study id, the task count and the screening
seeds changed:

```bash
uv run veritas prepare       --config configs/smoke.yaml
uv run veritas validate-gold --config configs/smoke.yaml
uv run veritas screen        --config configs/smoke.yaml --workers 2
uv run veritas status        --config configs/smoke.yaml
```

Pass criteria:
- **`validate-gold`:** at least 4 of the 5 gold patches are `resolved`. Look at
  `runs/actor1-smoke/gold.jsonl`.
- **`screen`:** reports `"failed": 0`, and each line of `runs/actor1-smoke/screen.jsonl` has a
  `grade` and a termination reason. Expect `finished` or `max_steps`, not `format_errors`.
- **`status`:** reports `"ledger": "verified"` and no `errors`.
- **Timing:** one screen unit takes about 5–10 minutes. Note it, because it calibrates the
  budget in docs §9.2.

If any check fails, see [Troubleshooting](#11-troubleshooting). Once everything passes, remove
the smoke run:
```bash
rm -rf runs/actor1-smoke
```

## 8. Run the study

**Keep long runs alive.** Several phases run for days, and the server must stay up throughout.
Run everything inside `tmux`, so a dropped SSH connection or a closed terminal does not stop it:

```bash
sudo apt-get install -y tmux
tmux new -s veritas        # window 0: the server (§7); Ctrl-b c opens window 1 for the phases
# detach: Ctrl-b d      re-attach later: tmux attach -t veritas
```

To keep a log of a phase, append `2>&1 | tee -a runs/phase.log` to its command.

**Back up `runs/` daily.** It holds weeks of results and exists only on this machine. Snapshot
images are not included and can be re-created. Use another disk or machine:

```bash
rsync -a --delete runs/ /path/to/backup/veritas-runs/
```


Run the phases in order, in terminal 2, with the server running in terminal 1. `C` stands for
`configs/study.yaml`, and every command starts with `uv run`.

Each phase prints a JSON summary and is **resumable**. If it is interrupted (Ctrl-C, reboot,
crash), run the same command again: units already recorded in
`runs/actor1-swelego8b-v1/ledger.jsonl` are skipped, and failed ones are retried. The approximate
times assume one 24 GB GPU and `--workers 3`.

| Step | Command | Output (under `runs/actor1-swelego8b-v1/`) | Check before continuing | Approx. time |
|---|---|---|---|---|
| 1 | `veritas prepare --config C` | `tasks.jsonl`, `tasks_manifest.json` | done in §6 (`eligible: 193`) | seconds |
| 2 | `veritas validate-gold --config C --workers 3` | `gold.jsonl` | most gold patches `resolved`; the rest are dropped automatically | 2–4 h |
| 3 | `veritas screen --config C --workers 3` | `screen.jsonl`, `traces/` | `failed: 0` | 2–4 days |
| 4 | `veritas split --config C` | `split.json` | counts for train/dev/confirm; ≥ 2 repositories in train | seconds |
| 5 | `veritas collect --config C --workers 3` | `collect.jsonl`, `checkpoints/*.json` | most checkpoints have ≥ 4 evidence items | ~1 day |
| 6 | `veritas label --config C --workers 2` | `labels/`, `features/`, `bsg/`, `base_files/` | no `unit_error` in `status` | ~1 day |
| 7 | `veritas validate --config C --workers 3` | `validate_plan.json`, `validate.jsonl` | **H2 gate** (below) | 3–4 days |
| 8 | `veritas train --config C` | `train/report.json`, `artifacts/` | `gate`, `maniple`, `linucb` artifacts listed in the report | < 1 h (CPU) |
| 9 | **Preregister** (below) | git commit | — | — |
| 10 | `veritas parents --config C --workers 3` | `parents.jsonl`, `parents/*.json` | `has_checkpoint: true` for most blocks | ~1 day |
| 11 | `veritas confirm --config C --workers 3` | `confirm.jsonl` | every block × arm present | 2–3 days |
| 12 | `veritas analyze --config C` | `analysis/report.md`, `analysis/report.json` | — | minutes |

**What each phase does.**
- **validate-gold:** grades every gold patch with the task's tests, so tasks the grader cannot
  reproduce are never used.
- **screen:** runs the bare actor 4 times per task. Only tasks it solves 1–3 times out of 4 are
  kept (the ZPD filter).
- **split:** assigns whole repositories to train, dev or confirm.
- **collect:** runs the actor with a neutral harness and saves a checkpoint at each new patch
  state, together with all seven evidence families produced there.
- **label:** scores the actor's likelihood of reaching a correct fix under every evidence subset
  (AEV_LL), and extracts hidden-state features.
- **validate:** branches real rollouts from a sample of checkpoints (AEV_RO) to check the cheap
  estimator.
- **train:** fits the predictors and freezes the GATE, MANIPLE and LinUCB policies.
- **parents** and **confirm:** run fresh tasks to their first checkpoint, then continue each one
  under every arm with matched budgets.

**H2 gate (after step 7).** Run `uv run veritas analyze --config C` and read
`Spearman(AEV_LL, AEV_RO)` in the RQ2 section of `analysis/report.md`.
- **ρ ≥ 0.2:** continue.
- **ρ < 0.2:** the likelihood estimator does not track real outcomes. Follow the pivot in
  docs/ARCHITECTURE.md §3, which uses rollout labels only, on fewer checkpoints.

**Preregistration (step 9).** Before any confirmation run, freeze the analysis inputs in git:

```bash
git add -f runs/actor1-swelego8b-v1/config.json runs/actor1-swelego8b-v1/split.json \
          runs/actor1-swelego8b-v1/train/report.json
git commit -m "Preregister actor 1: config, split, trained artifacts (hashes in train/report.json)"
```

`train/report.json` records the SHA-256 of every artifact. The confirm phase refuses an artifact
whose hash differs, so the commit fixes exactly what is tested.

## 9. Second actor (optional: H1c cross-actor, RQ5)

```bash
uv run hf download Qwen/Qwen3-Coder-30B-A3B-Instruct --revision b2cff646eb4bb1d68355c01b18ae02e7cf42d120 \
    --local-dir /models/Qwen3-Coder-30B-A3B-Instruct      # ~61 GB; served in 4-bit (bnb4)
```

1. Stop the actor 1 server (Ctrl-C in terminal 1), then start
   `uv run veritas serve --config configs/study_actor2.yaml`. `/info` must show
   `"quantization": "bnb4"`.
2. Run steps 1–3 of §8 with `configs/study_actor2.yaml`. The dataset is already downloaded.
3. Reuse actor 1's repository split:
   `uv run veritas split --config configs/study_actor2.yaml --reuse-split runs/actor1-swelego8b-v1/split.json`.
4. Run steps 5–12 with `configs/study_actor2.yaml`.
5. Score actor 1's checkpoints with actor 2, then analyze:
   ```bash
   uv run veritas cross-label --config configs/study_actor2.yaml --source runs/actor1-swelego8b-v1
   uv run veritas analyze --config configs/study_actor2.yaml --other runs/actor1-swelego8b-v1
   ```

Qwen3-Coder emits tool calls in its XML format (`<function=…><parameter=…>`). The parser accepts
both that format and SWE-Lego's JSON format. Both are tested by round trips through the real
chat templates.

## 10. Evaluate the results

`veritas analyze` writes `analysis/report.md` (human-readable) and `analysis/report.json` (every
number, for tables and plots). It can be re-run at any time; it only reads files. The sections map
to the hypotheses in docs/ARCHITECTURE.md §2 as follows.

| Report section | What it shows | Hypothesis and how to read it |
|---|---|---|
| **RQ1 Measurement** | Items labelled; harm rate (share of items with AEV ≤ 0) with a repository-clustered 95% CI; per-family table (n, mean AEV, harm rate, mean Shapley value) | **H1a** holds if the harm rate's CI lies above 0.30 |
| | Non-monotone checkpoints; mean interaction | **H1b**: the share of checkpoints where adding a family lowers value. A clearly non-zero share supports non-monotonicity |
| | Discriminative × valuable 2×2 table and Haldane odds ratio | Whether evidence that discriminates the bug (BSG) is also evidence the actor can use. An odds ratio near 1 means it is not |
| | Cross-actor Spearman (actor 2 report only, with `--other`) | **H1c** holds if ρ < 0.6, meaning evidence value depends on the actor |
| **RQ2 Validity** | Spearman(AEV_LL, AEV_RO); top-item minus bottom-item resolution with CI and exact McNemar p | **H2** holds if ρ ≥ 0.3 and top − bottom > 0 with p < 0.05 |
| **RQ3 Prediction** | Repository-grouped cross-validation for every model × feature set (AUROC, AUPRC, Spearman, pairwise accuracy, calibrated ECE); baselines (shuffled labels, task difficulty only) | **H3** holds if `full` (hidden states + item + state) beats `item` and `logprob` (AgentStop-style) on AUROC. Shuffled labels should give AUROC ≈ 0.5 |
| **RQ4 Control** | Resolved rate and mean credits per arm; paired contrasts GATE−ALL (primary), then GATE−FIX, GATE−MANIPLE, GATE−QUALITY and GATE−RESAMPLE, each on all blocks, on blocks whose parent was wrong (*recovery*) and on blocks whose parent was right (*regression*); Holm-adjusted secondary p-values; resolved-per-credit ratio | **H4** holds if GATE−ALL resolved-per-credit > 0 with a CI excluding 0, and the regression cohort is non-inferior (margin 2 points). `pairs_needed` gives the sample size a decisive test would need at the observed discordance |

More outputs:
- **`train/report.json`:** the GATE redundancy penalty λ, the τ-sensitivity table (out-of-fold
  value of the items GATE would deliver at each threshold) and the artifact hashes.
- **ORACLE, RANDOM_SAME_SIZE and SHUFFLED:** upper-bound and sanity arms in the RQ4 table. GATE
  should land between RANDOM_SAME_SIZE and ORACLE.
- **Unknown grades:** grades that are neither `resolved` nor `unresolved` (infrastructure or
  grader errors) are excluded from every rate and counted in the ledger.

## 11. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `uv run veritas status` shows `errors` | `grep unit_error runs/<id>/ledger.jsonl \| tail -1 \| python3 -m json.tool` shows the traceback. Fix the cause and re-run the phase; only failed and missing units run again |
| `docker: permission denied` | Your user is not in the `docker` group (§2), or you have not logged in again since adding it |
| `toomanyrequests` while pulling | Docker Hub rate limit: `docker login`, then re-run the pull |
| `workspace preparation failed` | The image is missing or broken. `docker pull <image>` and re-run. Persistent failures are dropped by `validate-gold` |
| Many screen units end with `format_errors` | The actor's output is not being parsed as tool calls. Open `runs/<id>/traces/<task>__<seed>.json`: the assistant turns before each format reminder hold the raw text. Check that `server.chat_template_kwargs` is `{enable_thinking: false}` for SWE-Lego |
| `context_exceeded` terminations or HTTP 413 | The conversation outgrew `server.max_context_tokens`. Lowering `agent.max_steps` or `agent.max_observation_chars` needs a new `study_id` |
| CUDA out of memory in the server | Another process is using the GPU (check `nvidia-smi`), or `max_context_tokens` is too high for your card. Lower it under a new `study_id` |
| `… was created with a different configuration; use a new study_id` | The config differs from the one the run directory was created with. Restore it, or use a new `study_id` |
| `LedgerCorrupt` | The ledger was edited or truncated. Restore it from a backup; never edit it by hand |

## 12. Disk hygiene

Checkpoint snapshots are Docker images tagged `veritas-snap:*`. They are needed until `validate`
and `confirm` finish. Check the space used with `docker system df`. After `confirm`, remove them:

```bash
docker images 'veritas-snap' -q | xargs -r docker rmi -f
```

## 13. Known limitations

- **Ablations and baselines not automated.** See the status table in S11: E5, E6, R6, R9, R10,
  G2, G4, G6–G10 and the mixed-effects robustness model have no command yet. E1–E3 need
  separate runs.
- **Pool size.** 193 eligible tasks (≈ 77 after gold validation and the ZPD screen) give about
  105 confirmation blocks. That is enough to detect a difference of about 12 points at 20%
  discordance, below the ≥ 400 tasks the power analysis asks for. Report RQ4 as an estimate with
  CIs. To enlarge the pool, point `data.hf_revision` at a newer SWE-rebench-V2 commit, use a new
  `study_id`, and re-run from step 1.
- **Actor 2 contamination.** Qwen3-Coder-30B-A3B was released on 2025-07-31, after the start of
  the task window (2025-05-01). Report its results with that caveat.
- **Hardware verification.** The Docker and CUDA paths are exercised for the first time by the
  smoke test in §7. Throughput numbers in docs §9.2 are planning estimates until then.

## TCAV: end-to-end runbook

*(Main-track follow-up to the VERITAS audit; on `main` since PR #1, developed on `tcav-main-track`.)*

TCAV asks whether the agent acts on the *information* in a feedback item or only on the fact that
feedback arrived. For each evidence item at a frozen v4 checkpoint, it samples the agent's next
action 16 times under NONE (neutral packet), REAL (the item), TWIN (the same item pointing at an
execution-checked irrelevant location, same format and length) and PARA (the v4 paraphrase).
A gold-hint ladder (L3 gold file + function, L2 gold file, L1 irrelevant location) is the
positive control. Design: `docs/superpowers/specs/2026-12-08-tcav-design.md`. Plan:
`docs/superpowers/plans/2026-12-08-tcav-stage0.md`. The v4 code, configs and results are not
changed; TCAV lives in `src/veritas/tcav/`, `configs/tcav/` and `tests/tcav/`.

**Implemented:** preflight; relevance (gold + FAIL_TO_PASS call trace); twins for every
family (F5–F7 by location substitution and actor rewrite, F1–F4 by the v4 producers run on
failing tests that never call gold code); the ladder; next-action sampling; the k-step
extension; the criterion check against the v4 branches (T5); the selector with its twin
acceptance check; end-to-end rollouts against the baselines (T7); one report with the
preregistered decisions (T1–T4 verdicts, the Mantel–Haenszel robustness check); A1 on
SWE-rebench-V2 (T12); paper macros and the T6 table from the reports (T13); the runner
`scripts/tcav_run.sh`. The spec's mixed-effects model is replaced, before any data, by the
Mantel–Haenszel check (addendum §4): it needs no new dependency.

**Preregistration:** `docs/superpowers/specs/2026-12-28-tcav-preregistration-addendum.md` fixes
T1–T7, δ = 0.05, exclusions and the run order. It is a DRAFT until the author reviews it. The author
replaces the status line (`Status: **DRAFT, …**`) with e.g. `Status: frozen 2027-01-02.`, commits
and pushes it (on any machine), and the GPU host runs `git pull`. This must happen **before the
first `sample` phase**; `scripts/tcav_run.sh` refuses to sample while the file is a draft, has
uncommitted changes or is not committed. An agent running this runbook must not change or commit
the addendum itself; it stops and asks the author.

**Rules for whoever runs this** (person or agent):
- Run every command from the repository root. Run long commands inside `tmux` (T0b).
- Never edit the v4 files: `src/veritas/*.py` outside `tcav/`, `configs/*.yaml` except as stated,
  `paper/`. TCAV code is in `src/veritas/tcav/`, `configs/tcav/`, `tests/tcav/`, `paper_tcav/`.
- Never edit a TCAV config after its run directory `runs/tcav/<tcav_id>/` exists: the run refuses
  it. To change a setting, use a new `tcav_id`, and report the change as a deviation.
- Never delete or hand-edit anything under `runs/` (ledgers are hash-chained). Back it up (T15).
- A gate failure is a result, not an error: stop, keep the files, and report it (T14).

### TCAV quick start: what to do, in order (one Linux server, no Docker)

Everything runs on **one Linux server, in one folder** (`~/veritas`), as a normal user. Docker is
not installed and nothing runs as a root service.

| Piece | Where it lives |
|---|---|
| Code and its Python environment | `~/veritas`, one environment `~/veritas/.venv`, made by `uv sync` |
| Datasets | `~/veritas/data/raw/` |
| Results | `~/veritas/runs/` |
| Model weights | `/home/user/models/` |
| vLLM (model server) | its own environment `~/vllm-env`: its torch version conflicts with the project's |
| Task environments | task images, stored and run by **Podman** as your own user |

**Why images are still needed.** Each benchmark task needs its own old Python version and pinned
packages, so ~300 tasks cannot share one Python environment. The benchmark ships each task's
environment as an image. Podman downloads and runs those images without Docker, without a daemon and
without root. It also keeps the agent's shell commands away from your files and the network. Do not
use `sandbox.kind: local` for results: it has no task environments and no isolation.

**Why some commands say `docker`.** The code calls a program named `docker`. T0b makes that name a
link to Podman, so no code or config changes.

Do these steps in order. Do not go on until the check in the last column is true.

| # | Do | Section | Go on when |
|---|---|---|---|
| 1 | Check the server: GPU, RAM, disk | T0 | it meets the table |
| 2 | Install the tools and Podman | T0b | all the T0b checks pass |
| 3 | Get the code, run `uv sync` and the tests | T1 | `55 passed` |
| 4 | Download the model, copy the v4 run data, pull the task images | T2 | `"ledger": "verified"`, every pull succeeded |
| 5 | Start vLLM in tmux window 0 | T3 | `curl` lists `actor1` |
| 6 | `scripts/tcav_run.sh smoke` in tmux window 1 | T4, T4b | exit code 0, `report.md` exists |
| 7 | The author reviews, freezes and commits the addendum; then `git pull` | "Preregistration" above | it is no longer a DRAFT |
| 8 | `scripts/tcav_run.sh stage0` | T5–T6 | `Stage 0 gate passed` |
| 9 | `scripts/tcav_run.sh stage1` | T7–T8 | the command finishes |
| 10 | Restart vLLM with less GPU memory, start the feature server, `scripts/tcav_run.sh t7` | T9–T10 | the command finishes |
| 11 | Start vLLM with Qwen3-Coder, `scripts/tcav_run.sh agent qwen3coder30b` (GPU ≥ 48 GB) | T11 | the command finishes |
| 12 | Start vLLM with A1 again, `scripts/tcav_run.sh rebench` | T3, T12 | the command finishes |
| 13 | Start vLLM with Devstral, `scripts/tcav_run.sh agent devstral` (GPU ≥ 48 GB) | T11 | the command finishes |
| 14 | `scripts/tcav_run.sh paper`, then `paper_tcav/build.sh` | T13 | the paper builds |

After every stage, back up the results (T15). If a command stops, read T14, fix the cause and run
the same command again: finished work is kept. With a 24 GB GPU, skip steps 11 and 13 and name them
in the paper as not run.

**What was tested without Docker (2026-12-28).** The unchanged sandbox code (`src/veritas/sandbox.py`)
ran on rootless Podman 4.9.3 on Ubuntu 24.04 with a small test image: isolation, limits, timeouts,
snapshot, restore, rebuild and parallel workers all worked, and the tree hash was the same as on
Docker. The real x86-64 benchmark images and the GPU path were **not** tested; the smoke run
(step 6) is their first test. v4 ran on Docker, so state the change of container engine in the
addendum before it is frozen.

### TCAV for ICML 2027: schedule

Deadlines (AoE): abstract **14 January 2027**, full paper **22 January 2027**. Run in this order
(addendum §5); if time runs out, cut from the bottom and name every cut run in the paper. Days are
planning estimates from the v4 collection rate (291 rollouts in about a day on a 16 GB GPU with 3
workers); Stage 0 measures the real sampling rate, so re-plan after it.

| Day | Command (the matching vLLM server must run, T3 / T11) | What it gives |
|---|---|---|
| 0 | T0b–T4 setup, copy the v4 data (T2), start vLLM (T3), `scripts/tcav_run.sh smoke` (T4b); the author commits the addendum | a working real path |
| 1 | `scripts/tcav_run.sh stage0` (T5–T6) | T1 gate, twin yield gate |
| 1–3 | `scripts/tcav_run.sh stage1` (T7–T8) | T2, T3, T4, k-step, T5 |
| 3–4 | `scripts/tcav_run.sh t7` (T9–T10; feature server next to vLLM) | selector, T7 for A1 |
| 4–7 | `scripts/tcav_run.sh agent qwen3coder30b` (T11) | T6 second agent, T4 on its labels |
| 7–9 | `scripts/tcav_run.sh rebench` (T12) | T6 post-cutoff benchmark |
| 9–11 | `scripts/tcav_run.sh agent devstral` (T11) | T6 second family |
| 12+ | `scripts/tcav_run.sh paper`, then `paper_tcav/build.sh` (T13) | every number in the paper |

The runner runs one stage unattended, retries a failed phase twice, and stops at every gate with
the reason (T1 not supported, twin yield below 50%, format gate or selector acceptance failed).
After a stop, fix the cause and rerun the same command: every phase resumes. Run it inside
`tmux` (`tmux new -s tcav`), so a closed terminal does not stop it. Worker counts:
`WORKERS_SAMPLE` (default 4), `WORKERS_DOCKER` (2), `WORKERS_COLLECT` (3). The T-step sections
below give each command on its own, for when a stage must be run by hand.

### T0. What TCAV needs (checklist)

Every model and dataset below was checked on 2026-12-28: each pinned revision exists, and none is
gated or private, so **no Hugging Face token and no API key are needed**.

| Need | What exactly | Link | Step |
|---|---|---|---|
| GPU | 1 NVIDIA GPU. A1 alone: 24 GB. Qwen3-Coder-30B-A3B and Devstral-Small: ≥ 48 GB (80 GB is comfortable). Driver with CUDA 12.x | — | T0b |
| CPU, RAM | ≥ 8 cores (task containers run on the CPU, 2 cores each), 64 GB RAM | — | — |
| Disk | ≥ 600 GB free on the **local** disk (not NFS) that holds Podman's images (default `~/.local/share/containers`; T0b step 4 moves it): ≈ 0.3 TB SWE-bench Lite images + rebench images + checkpoint snapshot images; plus 124 GB of model weights (`/home/user/models`) and the run directories | — | T0b |
| OS | Ubuntu 24.04, x86-64 (tested with its Podman 4.9; Ubuntu 22.04 ships Podman 3.4, not tested). Task images are x86-64; macOS cannot run them | — | T0b |
| Network | Downloads, image pulls, `git pull`. Task containers themselves run with `--network none` | — | — |
| Accounts | A free Docker Hub account (`podman login docker.io`). Docker Hub is only the website that hosts the images; Docker is not installed. Anonymous pulls are rate-limited and ~300 images are needed. No other account | https://hub.docker.com/signup | T0b |
| System software | NVIDIA driver, Podman (no Docker, no NVIDIA container toolkit), git, curl, tmux, rsync, build-essential, uv; optional TeX Live for the paper | https://podman.io/docs/installation, https://docs.astral.sh/uv/ | T0b |
| Code | `https://github.com/Abidur-Rahman-01/VERITAS`, branch `main` (public) | https://github.com/Abidur-Rahman-01/VERITAS | T1 |
| Python | 3.12 (from `.python-version`; uv downloads it) | — | T1 |
| Agent A1 | `Lego-X/SWE-Lego-Qwen3-8B` @ `00f37992485b78e9579a2674161d512781aee21e` (16 GB, Apache-2.0) | https://huggingface.co/Lego-X/SWE-Lego-Qwen3-8B | T2 |
| Agent 2 | `Qwen/Qwen3-Coder-30B-A3B-Instruct` @ `b2cff646eb4bb1d68355c01b18ae02e7cf42d120` (61 GB, Apache-2.0) | https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct | T11 |
| Agent 3 | `mistralai/Devstral-Small-2507` @ `bd165ab26cebbcc2eea2c4ecbfc07f3ac42b3c39` (47 GB, Apache-2.0) | https://huggingface.co/mistralai/Devstral-Small-2507 | T11 |
| Generation server | vLLM **0.32.0** in its own virtual environment; FP8 weights, FP8 KV cache, port 8000 | https://pypi.org/project/vllm/0.32.0/ | T3 |
| Feature server (GATE arm of T10 only) | `veritas serve` (this repository; HF transformers, NF4), port 8765 | — | T10 |
| Benchmark 1 | SWE-bench Lite, `SWE-bench/SWE-bench_Lite` @ `b0dde1093fe417d83b7184254edf8199c1f0dff5`, split `test` (300 tasks). Needed only to rebuild v4 (T2b) or for new agents (T11) | https://huggingface.co/datasets/SWE-bench/SWE-bench_Lite | T2b, T11 |
| Benchmark 1 images | one per task, `swebench/sweb.eval.x86_64.<instance id with "__" replaced by "_1776_">:latest`, e.g. `swebench/sweb.eval.x86_64.astropy_1776_astropy-12907:latest` | https://hub.docker.com/u/swebench | T2 |
| Benchmark 2 | SWE-rebench-V2, `nebius/SWE-rebench-V2` @ `d7608f017a29ab256400ad4b73d5248d97204966`, split `train`, Python tasks created on or after 2025-05-01 (193 after filters) | https://huggingface.co/datasets/nebius/SWE-rebench-V2 | T12 |
| Benchmark 2 images | one per task under `docker.io/swerebenchv2/`, named in the dataset | https://hub.docker.com/u/swerebenchv2 | T12 |
| A1 training ids (excluded from benchmark 2) | `Lego-X/SWE-Lego-Real-Data` @ `879c96b91dfa321b4d1c621d149a9200f8a1d118`, `Lego-X/SWE-Lego-Synthetic-Data` @ `3e745545b07516f8772d2b7ecc5d3bbee84c012c` (downloaded by `fetch-data`) | https://huggingface.co/datasets/Lego-X/SWE-Lego-Real-Data, https://huggingface.co/datasets/Lego-X/SWE-Lego-Synthetic-Data | T12 |
| v4 run data | `runs/actor1-lite-v4/` (tasks, split, checkpoint exports, labels, validation branches, trained gate) and `runs/actor1-lite-v4-scorer/` (paraphrases). Not in git, not downloadable: copied from the host that ran v4, or rebuilt | the v4 host | T2, T2b |
| Preregistration | the committed addendum (above) | this repository | before T5 |
| Paper build (optional, any machine) | `pdflatex` + `bibtex` (TeX Live) and the ICML 2027 style files | https://icml.cc/Conferences/2027/AuthorInstructions | T13 |

Time: about 12 days of mostly unattended running on one GPU for everything (schedule above).

### T0b. Install system software (once per machine)

```bash
# 1. NVIDIA driver: must list the GPU and a CUDA 12.x driver version.
nvidia-smi            # if missing: sudo ubuntu-drivers install, reboot, check again
                      # (WSL2: install the Windows NVIDIA driver; no Linux driver inside WSL)

# 2. Basic tools (build-essential: vLLM compiles kernels on first start).
sudo apt-get update
sudo apt-get install -y git curl tmux rsync build-essential ca-certificates

# 3. Podman, instead of Docker. Containers use only the CPU: no NVIDIA container toolkit.
sudo apt-get install -y podman uidmap slirp4netns dbus-user-session
grep "^$USER:" /etc/subuid /etc/subgid      # one line from each file; if empty:
                                            # sudo usermod --add-subuids 100000-165535 --add-subgids 100000-165535 "$USER"
sudo loginctl enable-linger "$USER"         # containers survive an SSH logout
mkdir -p ~/.local/bin ~/.config/containers
ln -sf "$(command -v podman)" ~/.local/bin/docker     # the code calls "docker"; this makes it Podman
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
echo 'unqualified-search-registries = ["docker.io"]' > ~/.config/containers/registries.conf

# 4. Only if your home disk has less than 600 GB free: keep the images on a bigger local disk.
#    Do this before the first pull. Replace /data/podman with your own folder.
sudo mkdir -p /data/podman && sudo chown "$USER" /data/podman
printf '[storage]\ndriver = "overlay"\ngraphroot = "/data/podman"\n' > ~/.config/containers/storage.conf

# 5. Log out, log in again over SSH (not with su or sudo), then check Podman:
docker info --format '{{.Host.Security.Rootless}}'    # true (an error means this is real Docker: check PATH)
podman info --format '{{.Store.GraphRoot}} {{.Host.CgroupsVersion}} {{.Host.CgroupControllers}}'
                                            # your image folder, v2, and a list with cpu, memory and pids
df -h "$(podman info --format '{{.Store.GraphRoot}}')"            # >= 600 GB free
podman run --rm --network none --memory 1g --cpus 1 --pids-limit 100 docker.io/library/alpine:3.20 echo ok   # ok
podman login docker.io                      # Docker Hub account: raises the pull rate limit

# 6. uv (Python package and project manager).
curl -LsSf https://astral.sh/uv/install.sh | sh
exec "$SHELL" -l                    # new shell so that `uv` is on PATH
uv --version

# 7. Optional, only to build the paper on this machine (about 2 GB):
sudo apt-get install -y texlive-latex-extra texlive-fonts-recommended texlive-science
```

Keep long runs alive with `tmux`: `tmux new -s tcav` opens a session; `Ctrl-b c` opens a new
window (use window 0 for vLLM, window 1 for the runner); `Ctrl-b d` detaches; `tmux attach -t tcav`
re-attaches after an SSH drop.

If `cpu` is missing from the controllers list, allow it once, then log out and in again:

```bash
sudo mkdir -p /etc/systemd/system/user@.service.d
printf '[Service]\nDelegate=cpu cpuset io memory pids\n' | sudo tee /etc/systemd/system/user@.service.d/delegate.conf
sudo systemctl daemon-reload
```

No admin rights on the server? Ask the administrator to run the `sudo` lines of steps 1–3 once.
Everything after that runs as your normal user.

### T1. Get the code on the GPU host

```bash
git clone https://github.com/Abidur-Rahman-01/VERITAS.git veritas   # skip if already cloned
cd veritas
git fetch && git checkout main && git pull          # TCAV was merged to main in PR #1
uv sync --extra dev --extra gpu --extra data
uv run python -c "import torch; print(torch.cuda.is_available())"    # must print True
uv run ruff check src/veritas/tcav tests/tcav   # All checks passed!
uv run pytest -q tests/tcav          # expected: 55 passed (no GPU, no containers needed)
uv run pytest -q                     # whole suite: 130 passed, 1 skipped (about 10 min)
```

- `uv sync` installs Python 3.12 and every dependency from `uv.lock`. Always pass all three
  extras: `uv sync` removes packages it was not asked for.
- If `cuda.is_available()` prints `False`, the torch build does not match the driver. Install
  the CUDA build that matches `nvidia-smi`, e.g.
  `uv pip install torch --index-url https://download.pytorch.org/whl/cu126`, and check again.
- The one skipped test needs `data/raw/swe_bench_lite.jsonl`; it runs after `fetch-data` (T11).
  `uv run ruff check .` (whole repo) reports 15 known findings in v4 files; they are expected.
- To get later changes (for example the committed addendum): `git pull`, then `uv sync --extra dev --extra gpu --extra data`.

### T2. Download the model, the task images and the v4 data

**Model** (the path is the one the v4 configs name; keep it, so no config changes):

```bash
sudo mkdir -p /home/user/models && sudo chown "$USER" /home/user/models
uv run hf download Lego-X/SWE-Lego-Qwen3-8B --revision 00f37992485b78e9579a2674161d512781aee21e \
    --local-dir /home/user/models/SWE-Lego-Qwen3-8B
```

If you put the weights elsewhere, add `server_overrides: {model_path: /your/path}` to every
TCAV config you run (never edit the v4 configs). The client renders prompts and counts tokens
with this local tokenizer and `configs/templates/qwen3_plain.jinja`.

**v4 run data.** TCAV reads the v4 data **through the v4 config files** (`root` + `study_id`,
relative to the repository root); it never writes there, only to `runs/tcav/<tcav_id>/`.

| What | Path | Config |
|---|---|---|
| tasks, split, checkpoint exports, labels, ledger, `validate_plan.json`, `validate.jsonl`, `train/` | `runs/actor1-lite-v4/` | `configs/swe_bench_lite_v4.yaml` |
| paraphrases (PARA condition) | `runs/actor1-lite-v4-scorer/variants/_paraphrases/` | `configs/swe_bench_lite_v4_scorer.yaml` |

Where the v4 data comes from decides what to do:

| Case | Do |
|---|---|
| This machine ran v4 (the directories exist in `runs/`) | nothing; check with `uv run veritas status` below |
| Another machine ran v4 and can be reached | copy both directories with `rsync` (below) |
| The v4 run exists nowhere | rebuild it (T2b; days of GPU time, new checkpoints) |

Copy (replace `OLD_HOST` and the path with the old machine's SSH name and repository path; run
directories are not in git):

```bash
mkdir -p runs
rsync -a --info=progress2 OLD_HOST:veritas/runs/actor1-lite-v4        runs/
rsync -a --info=progress2 OLD_HOST:veritas/runs/actor1-lite-v4-scorer runs/
uv run veritas status --config configs/swe_bench_lite_v4.yaml     # must show "ledger": "verified"
ls runs/actor1-lite-v4/checkpoints | wc -l                        # about 573 checkpoint exports
test -f runs/actor1-lite-v4/validate_plan.json && test -d runs/actor1-lite-v4/train && echo ok
```

Only if the directory must stay elsewhere, set `source.run_dir` in every TCAV config before its
first run.

**Task images.** Every checkpoint export names a snapshot image (`snapshot_id`) with
the agent's workspace. Snapshots exist only on the host that ran v4 (`docker save` there
and `podman load` here can move them, but this is optional). Where a snapshot is missing, TCAV starts the task's base image, applies the
export's `diff` and refuses the checkpoint unless the tree hash matches. So pull the base images
in any case:

```bash
uv run python -c "import json; print('\n'.join(sorted({json.loads(l)['image'] for l in open('runs/actor1-lite-v4/tasks.jsonl')})))" > images_lite.txt
wc -l images_lite.txt
xargs -n1 -P4 podman pull < images_lite.txt     # re-run until every pull succeeds (~0.3 TB)
```

### T2b. Only if the v4 run is gone: rebuild it

This repeats the v4 study (days of GPU time) and gives **new** checkpoints, so TCAV results
then refer to the rebuilt run, not to the run in the workshop paper. Start vLLM first (T3),
and the feature server where noted.

```bash
V4=configs/swe_bench_lite_v4.yaml
uv run veritas fetch-data    --config $V4          # SWE-bench Lite @ b0dde10…, data/raw/swe_bench_lite.jsonl
uv run veritas prepare       --config $V4
# pull the images listed in runs/actor1-lite-v4/tasks.jsonl (T2), then:
uv run veritas validate-gold --config $V4 --workers 3
uv run veritas screen        --config $V4           # no screening seeds in v4: passes all tasks through
uv run veritas split         --config $V4
uv run veritas collect       --config $V4 --workers 3
uv run veritas label         --config $V4 --workers 3
uv run veritas variant       --config configs/swe_bench_lite_v4_scorer.yaml \
                             --source runs/actor1-lite-v4 --variant paraphrase --workers 3
uv run veritas validate      --config $V4 --workers 3    # the 240 branches TCAV's T5 check uses
# stop vLLM, start the feature server (uv run veritas serve --config $V4), then:
uv run veritas features      --config $V4
uv run veritas train         --config $V4               # the frozen GATE used by step T10
```

Every command resumes when run again. Check each summary for `"failed": 0` before the next one.

### T3. Start the agent's generation server (vLLM)

vLLM lives in its own virtual environment (its torch pin must not change the project's):

```bash
uv venv --python 3.12 ~/vllm-env && source ~/vllm-env/bin/activate
uv pip install "vllm==0.32.0"      # the version v4 used (docs/STUDY_3DAY.md §16)
vllm --version                     # 0.32.0
deactivate
```

SWE-Lego's `config.json` stores `max_position_embeddings` as a float, which vLLM rejects. Make a
vLLM view of the model with integer fields; the weights are symlinks, nothing is copied:

```bash
uv run python - <<'EOF'
import json, os, pathlib
src = pathlib.Path("/home/user/models/SWE-Lego-Qwen3-8B")
dst = pathlib.Path("/home/user/models/SWE-Lego-Qwen3-8B-vllm"); dst.mkdir(exist_ok=True)
for f in src.iterdir():
    if f.name != "config.json" and not (dst / f.name).exists():
        os.symlink(f, dst / f.name)
cfg = json.loads((src / "config.json").read_text())
cfg = {k: int(v) if isinstance(v, float) and v.is_integer() and k.endswith(("_embeddings", "_size", "_layers", "_heads")) else v
       for k, v in cfg.items()}
(dst / "config.json").write_text(json.dumps(cfg, indent=2))
print("ok", dst)
EOF
```

Start it in its own terminal (or `tmux new -s vllm`) and leave it running:

```bash
source ~/vllm-env/bin/activate
vllm serve /home/user/models/SWE-Lego-Qwen3-8B-vllm \
    --served-model-name actor1 --host 127.0.0.1 --port 8000 \
    --quantization fp8 --kv-cache-dtype fp8 --enable-prefix-caching \
    --max-model-len 49152 --gpu-memory-utilization 0.90 --seed 0
# wait for "Application startup complete", then from the repo, in another terminal:
curl -s http://127.0.0.1:8000/v1/models     # lists "actor1"
```

- Keep weights, FP8, the served name and `--max-model-len 49152` unchanged: those are the v4
  settings, so samples stay on-policy with the v4 checkpoints, and TCAV checks every prompt
  against the 49,152-token limit of the v4 config.
- If kernel compilation fails (no C/C++ compiler on the host), add
  `VLLM_ATTENTION_BACKEND=TRITON_ATTN` in front of `vllm serve`, as on the v4 host.
- TCAV needs only this server. The HF feature server is needed only for the GATE arm (T10).

### T4. Preflight (read-only)

```bash
uv run python -m veritas.tcav preflight --config configs/tcav/stage0_a1_lite.yaml
cat runs/tcav/a1-lite-stage0/preflight.json
```

It checks: the v4 run dir exists and its ledger verifies; `tasks.jsonl` and `split.json`; at
least 25 checkpoints with F5/F6 items (and freezes the selection in `selection.json`); labels and
paraphrases (warnings only); a snapshot or base image for every selected checkpoint; a real
one-token generation from the agent; transcript + packet + 1,536 new tokens within the context
limit. Exit code 1 names what is missing. **Do not continue until `"ok": true`.**

### T4b. Smoke run on the real path (minutes)

The tests use a local sandbox and a fake model. This run checks the real path once on the host:
snapshot restore (or base image + `diff` with the tree-hash check), the FAIL_TO_PASS
coverage trace, the twin rewrite by the agent, vLLM sampling and the report. It uses 2
checkpoints and 2 samples, has its own run directory and is not part of any result.

```bash
M=configs/tcav/smoke_a1_lite.yaml
uv run python -m veritas.tcav all    --config $M --workers 2   # preflight, relevance, twins, sample, report
cat runs/tcav/a1-lite-smoke/report.md
```

Check: exit code 0; `runs/tcav/a1-lite-smoke/units/` holds 2 checkpoint files with twins built or
an exclusion reason per item; `samples/` holds sample files for every condition; `report.md` exists.
Parse failures and "no action" shares are in the report; a 100% share means the agent's output
is not being parsed, so stop and look at one sample file. If a step fails, fix it here, then run
Stage 0 (a fresh `tcav_id`, so the smoke run never mixes with results).

### T5. Stage 0a: base rate and twin yield (no condition contrasts)

Commit the preregistration addendum first (see the start of this section).

```bash
C=configs/tcav/stage0_a1_lite.yaml
uv run python -m veritas.tcav relevance --config $C --workers 2
uv run python -m veritas.tcav twins     --config $C
uv run python -m veritas.tcav sample    --config $C --only NONE --workers 4
uv run python -m veritas.tcav report    --config $C
```

Read `runs/tcav/a1-lite-stage0/report.md`: NONE base rate, ceiling exclusions, coverage status,
and twin/ladder exclusions by reason. (The spec wrote the addendum after this step; for ICML it is
committed before it, so no rule depends on this base rate.)

Then the observed-family twin yield (second Stage 0 gate line, no sampling):

```bash
Y=configs/tcav/stage0_observed_yield.yaml
uv run python -m veritas.tcav preflight --config $Y
uv run python -m veritas.tcav relevance --config $Y --workers 2
uv run python -m veritas.tcav twins     --config $Y --workers 2
uv run python -m veritas.tcav report    --config $Y
```

`runs/tcav/a1-lite-stage0-observed/report.md`, section "Twin yield by family": the gate needs
yield ≥ 50% for F1 or F2. Exclusion reasons (e.g. `no_irrelevant_failing_test`, `length`,
`frame_in_gold_file`) say why twins were not built.

### T6. Stage 0b: contrasts and the T1 gate

```bash
uv run python -m veritas.tcav sample --config $C --workers 4
uv run python -m veritas.tcav report --config $C
```

`report.md` gives the ladder means, L3 − L1 with a task-clustered 95% CI, **`supported`** (the
Stage 0 gate), the section "Preregistered decisions" (T2, T3, T4 verdicts and the Mantel–Haenszel
check), presence (TWIN − NONE) and information (REAL − TWIN) per family and stratum, the
|REAL − PARA| noise floor, split-half reliability, and no-action shares. Every phase is
resumable: rerun the same command after an interruption; finished units are skipped. A changed
config is refused for an existing run dir; use a new `tcav_id`.

### T7. Stage 1: all families, k-step extension

Only if the Stage 0 gate passed (the committed addendum already fixes T2–T7, margins and
exclusions):

```bash
S=configs/tcav/stage1_a1_lite.yaml
uv run python -m veritas.tcav preflight --config $S
uv run python -m veritas.tcav relevance --config $S --workers 2
uv run python -m veritas.tcav twins     --config $S --workers 2
uv run python -m veritas.tcav sample    --config $S --workers 4
uv run python -m veritas.tcav kstep     --config $S --workers 2   # k = 10 rollouts + grading
uv run python -m veritas.tcav report    --config $S
```

`report.md`: presence and information per family, stratum and pooled group (`observed` = F1–F4,
`opinion` = F5–F6), the preregistered T2/T3/T4 decisions, the k-step information effect on the FAIL_TO_PASS pass fraction and its
correlation with the next-action effect.

### T8. Criterion check against the v4 branches (T5, secondary)

```bash
K=configs/tcav/criterion_a1_lite.yaml
uv run python -m veritas.tcav preflight --config $K
uv run python -m veritas.tcav relevance --config $K
uv run python -m veritas.tcav twins     --config $K
uv run python -m veritas.tcav sample    --config $K --workers 4
uv run python -m veritas.tcav report    --config $K
```

It reads `runs/actor1-lite-v4/validate_plan.json` and `validate.jsonl` (read-only). Section
"T5 criterion check": ρ(information, Δresolved / ΔF2P) vs ρ(AEV_LL, same) on the same surviving
units, a task-clustered CI on the difference, dropped units by reason, and the outcome's
seed-to-seed reliability (the ceiling).

### T9. Stage 2: selector and its acceptance check

```bash
uv run python -m veritas.tcav train-selector --config $S
cat runs/tcav/a1-lite-stage1/selector/report.json
```

`acceptance.passed` must be true (held-out repositories: the selector ranks real items above
their twins, CI above chance) before T10 is run. If it is false, report it: the runtime
features do not see the information in the items.

### T10. T7 end-to-end rollouts on held-out tasks

The GATE arm (the v4 AEV_LL gate) reads hidden-state features at every checkpoint, so the HF
feature server must run **next to** vLLM, and `runs/actor1-lite-v4/train/` must exist. On one
24 GB GPU, restart vLLM with `--gpu-memory-utilization 0.55` (FP8 weights ≈ 9 GB + KV cache);
on a 48 GB GPU use `0.6`, on an 80 GB GPU `0.75`, so that about 16–20 GB stay free for the
feature server (it peaked at 15.9 GB in v4). Then start the feature server in a third terminal:

```bash
uv run veritas serve --config configs/swe_bench_lite_v4.yaml     # port 8765, NF4
curl -s http://127.0.0.1:8765/info                                # answers when ready
```

If the feature server runs out of memory, remove `GATE` from `evaluate.arms` in
`configs/tcav/stage1_a1_lite.yaml` **before** the first `evaluate` run (once a run directory
exists, a changed config needs a new `tcav_id`), and report T7 without the gate.

```bash
uv run python -m veritas.tcav evaluate --config $S --workers 2
uv run python -m veritas.tcav report   --config $S
```

Section "T7 end-to-end": resolve rate, tokens, credits and items delivered per arm; TCAV vs
each baseline on paired (task, seed) blocks with task-clustered CIs and Holm-adjusted McNemar
p-values. Every rollout is one file under `evaluate/`; reruns resume.

### T11. More agents: Qwen3-Coder-30B-A3B and Devstral-Small (no code change)

Each agent is measured on **its own** checkpoints (on-policy), collected with the v4 harness on
the same SWE-bench Lite tasks and the same repository split as A1. Run the agents one after
another; each needs the GPU to itself.

| Agent | Hugging Face repo @ revision | Size | Served as | Study config | TCAV config |
|---|---|---|---|---|---|
| A1 SWE-Lego-Qwen3-8B | `Lego-X/SWE-Lego-Qwen3-8B` @ `00f37992…` | 16 GB | `actor1` | `configs/swe_bench_lite_v4.yaml` | `configs/tcav/stage1_a1_lite.yaml` |
| Qwen3-Coder-30B-A3B | `Qwen/Qwen3-Coder-30B-A3B-Instruct` @ `b2cff646eb4bb1d68355c01b18ae02e7cf42d120` | 61 GB | `qwen3coder30b` | `configs/swe_bench_lite_v4_qwen3coder30b.yaml` | `configs/tcav/stage1_qwen3coder30b.yaml` |
| Devstral-Small-2507 (24B) | `mistralai/Devstral-Small-2507` @ `bd165ab26cebbcc2eea2c4ecbfc07f3ac42b3c39` | 47 GB | `devstral` | `configs/swe_bench_lite_v4_devstral.yaml` | `configs/tcav/stage1_devstral.yaml` |

All agents run with FP8 weights and FP8 KV cache at a 49,152-token context, so they differ in
weights, not in harness limits. GPU memory: Qwen3-Coder ≈ 31 GB of FP8 weights, Devstral ≈ 24 GB,
plus KV cache, so both need a GPU of at least 48 GB. `veritas label` for Qwen3-Coder scores on the
same vLLM server (its config sets `score_url`); no feature server is needed for these agents,
because their T7 has no GATE arm and the selector uses log-probability features only.

What each agent provides:

| | A1 | Qwen3-Coder-30B | Devstral |
|---|---|---|---|
| Next-action TCAV (T2, T3), ladder, k-step | yes | yes | yes |
| PARA noise floor | v4 paraphrases | made in the `twins` phase | made in the `twins` phase |
| AEV_LL labels (T4) | v4 | `veritas label` | **no**: no teacher-forced scoring through a chat endpoint |
| Criterion check (T5), GATE arm (T7) | yes | not run | no |

**1. Download** (both):

```bash
uv run hf download Qwen/Qwen3-Coder-30B-A3B-Instruct --revision b2cff646eb4bb1d68355c01b18ae02e7cf42d120 \
    --local-dir /home/user/models/Qwen3-Coder-30B-A3B-Instruct
uv run hf download mistralai/Devstral-Small-2507 --revision bd165ab26cebbcc2eea2c4ecbfc07f3ac42b3c39 \
    --local-dir /home/user/models/Devstral-Small-2507
```

**2. Prepare the agent's study** (no GPU; reuses A1's tasks, gold validation and split). Shown
for Qwen3-Coder; for Devstral use `A=configs/swe_bench_lite_v4_devstral.yaml`:

```bash
A=configs/swe_bench_lite_v4_qwen3coder30b.yaml
test -f data/raw/swe_bench_lite.jsonl || uv run veritas fetch-data --config $A
uv run veritas prepare       --config $A
uv run veritas validate-gold --config $A --workers 3
uv run veritas screen        --config $A
uv run veritas split         --config $A --reuse-split runs/actor1-lite-v4/split.json
```

**3. Start vLLM for the agent** (stop any other vLLM first; one terminal, leave it running):

```bash
source ~/vllm-env/bin/activate
# Qwen3-Coder-30B-A3B
vllm serve /home/user/models/Qwen3-Coder-30B-A3B-Instruct \
    --served-model-name qwen3coder30b --host 127.0.0.1 --port 8000 \
    --quantization fp8 --kv-cache-dtype fp8 --enable-prefix-caching \
    --max-model-len 49152 --gpu-memory-utilization 0.90 --seed 0
# Devstral-Small-2507 (Mistral tokenizer: vLLM renders the prompt)
vllm serve /home/user/models/Devstral-Small-2507 \
    --tokenizer-mode mistral --config-format mistral --load-format mistral \
    --served-model-name devstral --host 127.0.0.1 --port 8000 \
    --quantization fp8 --kv-cache-dtype fp8 --enable-prefix-caching \
    --max-model-len 49152 --gpu-memory-utilization 0.90 --seed 0
curl -s http://127.0.0.1:8000/v1/models      # lists the served name
```

**4. Format gate** (20 bare smoke rollouts; the agent must use the v4 OpenHands tool format):

```bash
T=configs/tcav/stage1_qwen3coder30b.yaml      # or configs/tcav/stage1_devstral.yaml
uv run python -m veritas.tcav format-gate --config $T --workers 3
cat runs/tcav/qwen3coder30b-lite-stage1/format_gate.json
```

`"passed": true` needs fewer than 5% malformed turns and at least 4 of 20 resolved. Report the
numbers either way. **If it fails, stop for this agent**: the fallback (a native
function-calling profile) changes v4 code and needs a separate decision (spec §7).

**5. Collect the agent's checkpoints** (days; resumable):

```bash
uv run veritas collect --config $A --workers 3
uv run veritas status  --config $A
# Qwen3-Coder only, optional, for T4 (AEV_LL on its own checkpoints, scored on vLLM):
uv run veritas label   --config $A --workers 3
```

**6. TCAV Stage 1 on the agent's checkpoints**:

```bash
uv run python -m veritas.tcav preflight --config $T
uv run python -m veritas.tcav relevance --config $T --workers 2
uv run python -m veritas.tcav twins     --config $T --workers 2   # also writes PARA paraphrases
uv run python -m veritas.tcav sample    --config $T --workers 4
uv run python -m veritas.tcav kstep     --config $T --workers 2
uv run python -m veritas.tcav report    --config $T
```

`runs/tcav/<tcav_id>/report.md` has the same sections as A1's, so the agents are compared section
by section (presence, information, ladder, k-step).

**7. Selector and T7 rollouts for the agent** (same as T9–T10, without the GATE arm, which needs
v4 AEV_LL artefacts this agent does not have; the configs already leave it out):

```bash
uv run python -m veritas.tcav train-selector --config $T
cat runs/tcav/<tcav_id>/selector/report.json     # acceptance.passed must be true before evaluate
uv run python -m veritas.tcav evaluate       --config $T --workers 2
uv run python -m veritas.tcav report         --config $T
```

**API or other local models.** The model is configuration only:
`configs/tcav/example_other_local_agent.yaml` and `configs/tcav/example_api_agent.yaml` (the key
is read from an environment variable) show the two cases. The same rule holds: collect the
agent's own checkpoints first, then point `source.config` at its study config.

### T12. A1 on SWE-rebench-V2 (T6: benchmark after the training cutoff)

A1's own checkpoints on SWE-rebench-V2 Python tasks created on or after 2025-05-01 (193 tasks after
the filters; SWE-Lego training ids removed), collected with the v4 harness
(`configs/swe_rebench_v2_v4.yaml`: the v4 Lite config with the rebench data section and the
image's own WORKDIR). Same vLLM server as A1 (T3). Images: `docker.io/swerebenchv2/*`, one per
task, named in the dataset.

```bash
R=configs/swe_rebench_v2_v4.yaml
T=configs/tcav/stage1_a1_rebench.yaml
uv run veritas fetch-data    --config $R          # data/raw/swe_rebench_v2.jsonl + exclude_swelego_ids.txt
uv run veritas prepare       --config $R
uv run python -c "import json; print('\n'.join(sorted({json.loads(l)['image'] for l in open('runs/actor1-rebench-v4/tasks.jsonl')})))" > images_rebench.txt
xargs -n1 -P4 podman pull < images_rebench.txt    # re-run until every pull succeeds
uv run veritas validate-gold --config $R --workers 3
uv run veritas screen        --config $R
uv run veritas split         --config $R
uv run python -m veritas.tcav format-gate --config $T --workers 3   # harness check, see below
uv run veritas collect       --config $R --workers 3
uv run python -m veritas.tcav preflight --config $T
uv run python -m veritas.tcav relevance --config $T --workers 2
uv run python -m veritas.tcav twins     --config $T --workers 2     # also writes PARA paraphrases
uv run python -m veritas.tcav sample    --config $T --workers 4
uv run python -m veritas.tcav kstep     --config $T --workers 2
uv run python -m veritas.tcav report    --config $T
```

(`scripts/tcav_run.sh rebench` runs all of this.) The format gate here is a **harness check**,
not an agent gate: `runs/tcav/a1-rebench-stage1/format_gate.json` must show under 5% malformed
turns and at least 1 of 20 resolved. The v4 harness was built on SWE-bench images; if malformed
turns are high or no task resolves, look at one rollout (the interpreter path shown to the agent,
`/opt/miniconda3/envs/testbed/bin/python`, may not exist in rebench images) before collecting.
No labels, criterion check or T7 on rebench (addendum §5).

### T13. Paper numbers and the manuscript

```bash
scripts/tcav_run.sh paper      # python -m veritas.tcav.paper over every finished report
paper_tcav/build.sh            # needs pdflatex/bibtex and the ICML 2027 style files
```

`paper_tcav/generated/macros.tex` holds one `\newcommand` per number (prefixed by the run),
`t6_table.tex` the T6 table with Cochran's Q and I², `results.json` the config digest of every
report used. The paper reads only these files; a number whose run has not finished prints as
**??**. Copy `icml2027.sty` and `icml2027.bst` from the official author kit
(https://icml.cc/Conferences/2027/AuthorInstructions) into `paper_tcav/` (not redistributed
here). `paper_tcav/refs.bib` entries marked `TODO verify` must be replaced with verified metadata
before submission.

### T14. Troubleshooting (TCAV)

| Symptom | Cause and fix |
|---|---|
| Runner prints `STOP: vLLM on port 8000 does not serve '<name>'` | Start (or restart) vLLM with the served name of that stage (T3, T11 step 3): `actor1` for smoke, stage0, stage1, t7, rebench |
| `STOP: … is still a DRAFT` | The addendum is not frozen. Only the author may freeze it (see the start of this section); then `git pull` |
| `preflight.json` has `"ok": false` | The failing check names what is missing: `run_dir`/`ledger` → T2; `tasks` → v4 data incomplete; `checkpoints` → fewer checkpoints with items of the selected families than `select.n_checkpoints` (wrong or incomplete source run); `snapshots` → pull the base images (T2); `backend` → vLLM not running or wrong served name; `context` → prompts over 49,152 tokens: vLLM must run with `--max-model-len 49152`. `labels` and `paraphrases` are warnings only |
| A phase prints `"failed": N` with N > 0 | `grep unit_error runs/tcav/<tcav_id>/ledger.jsonl \| tail -3` shows the error of each failed unit. Fix the cause, rerun the same command: only failed and missing units run again. Transient vLLM disconnects are retried by the runner |
| `… was created with a different configuration` | The TCAV config changed after its run started. Restore it (`git checkout configs/tcav/<file>`), or use a new `tcav_id` and report the deviation |
| `toomanyrequests` while pulling images | Docker Hub rate limit: `podman login docker.io`, then rerun the pull |
| `docker: command not found`, or `docker info --format '{{.Host.Security.Rootless}}'` fails | The `docker` name does not point to Podman: repeat T0b step 3 and open a new shell |
| Podman: `short-name … did not resolve` | `~/.config/containers/registries.conf` is missing: T0b step 3 |
| Podman: a cgroup or `controller … is not available` error | The `cpu`/`memory`/`pids` limits are not allowed for your user: the `delegate.conf` fix in T0b. Log in over SSH, not with `su` |
| `no space left on device` | Podman's disk is full: `podman system df`. Old snapshots of finished TCAV runs can go: `podman images --format '{{.Repository}}:{{.Tag}}' \| grep '^localhost/veritas-snap:' \| xargs -r podman rmi` (only after every stage that reads those checkpoints is done; T2 falls back to base image + diff anyway) |
| vLLM: CUDA out of memory at start | Another process holds the GPU (`nvidia-smi`), or `--gpu-memory-utilization` is too high next to the feature server (T10) |
| vLLM: kernel compilation fails | `sudo apt-get install -y build-essential`, or start with `VLLM_ATTENTION_BACKEND=TRITON_ATTN vllm serve …` |
| Format gate fails for an agent (`"passed": false`) | A result: stop for that agent and report `format_gate.json` (spec §7). Do not change the harness |
| `no_action` share near 100% in `report.md` | The agent's replies are not parsed as tool calls: wrong served model on port 8000, or the wrong chat template. Look at one file under `runs/tcav/<tcav_id>/samples/` |
| Stage 0 gate stops the runner (T1 not supported or twin yield < 50%) | A preregistered result: do not start Stage 1. Keep the files and report (addendum §3) |

### T15. Results: what to keep and send back

Everything the paper needs is under `runs/tcav/` and `paper_tcav/generated/`. After each stage,
copy them off the machine (they exist nowhere else):

```bash
rsync -a runs/tcav/ BACKUP_HOST:veritas-backup/runs-tcav/
rsync -a paper_tcav/generated/ BACKUP_HOST:veritas-backup/paper-generated/
```

| File | Content |
|---|---|
| `runs/tcav/<tcav_id>/report.md`, `report.json` | every number of that run, with the preregistered decisions |
| `runs/tcav/<tcav_id>/preflight.json`, `selection.json`, `config.json` | what was run, on what, with which config |
| `runs/tcav/<id>/format_gate.json`, `selector/report.json` | agent gate and selector acceptance |
| `paper_tcav/generated/macros.tex`, `t6_table.tex`, `results.json` | the paper's numbers (T13) |
| `runs/<study_id>/` of each new collection (Qwen3-Coder, Devstral, rebench) | the agents' own checkpoints; back them up too |

## Rules the code enforces

- **The configuration is frozen per run directory.** A changed config is refused; use a new `study_id`.
- **The runtime never reads outcome-plane files:** `gold.jsonl`, `labels/`, `bsg/`, `base_files/`
  and grades. Feature names are checked against outcome-plane words in the tests.
- **Artifacts are hash-pinned.** A predictor whose file hash differs from `train/report.json` is refused.
- **Unknown grades are never counted as passes or failures.**
- **Every arm sees the same evidence,** produced once at the branching checkpoint and charged
  equally. Arms are rendered by one renderer under one token cap.
- **Hack-free workspaces.** Each container starts with its git history removed and a single base
  commit. It has no network access.

## Code map

| Module | Role |
|---|---|
| `datafetch.py`, `tasks.py` | Pinned dataset download and exclusion ids; eligibility filters; repository-disjoint split |
| `sandbox.py` | Network-less container workspace per branch (Podman for TCAV, through the `docker` command name) (per-image WORKDIR, git history removed); snapshot/restore. `LocalSandbox` for tests |
| `tools.py`, `agent.py` | `execute_bash` / `str_replace_editor` / `finish` agent loop (JSON and Qwen3-Coder XML tool calls); checkpoint on every new patch state (max K) |
| `producers.py`, `evidence.py` | Evidence families F1–F7, exact-hash validity rule, common renderer with a tokenizer-measured cap |
| `policies.py` | Arms NONE, ALL, FIX, MANIPLE, QUALITY, LINUCB, GATE, ORACLE, RANDOM_SAME_SIZE, SHUFFLED (RESAMPLE in `study.py`) |
| `hfserver.py`, `backend.py` | One GPU process serving generation, teacher-forced scoring (shared-prefix KV reuse) and hidden states |
| `refset.py`, `aev.py` | Reference fixes in the actor's edit format; AEV_LL over all family subsets, item singletons/LOO, exact Shapley |
| `grading.py`, `bsg.py` | Independent SWE-bench-semantics grading; bug-discrimination labels |
| `features.py`, `probe.py` | Runtime-legal features; grouped-CV predictors, calibration, hash-pinned artifacts |
| `study.py`, `analysis.py`, `stats.py` | Resumable phases, hash-chained ledger, RQ1–RQ4 report (exact McNemar, cluster bootstrap, Holm) |
