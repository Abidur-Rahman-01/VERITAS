# VERITAS

**A validity audit of gold-likelihood context utility at coding-agent checkpoints.** Harnesses
insert evidence (test output, tracebacks, localization hints, plans) into a coding agent's
context. The cheapest way to value an item is the change it causes in the model's likelihood of a
reference fix (AEV_LL, "CXMI"); several retrievers and context filters are trained on this label.
VERITAS measures that label at 570 frozen checkpoints of a multi-turn repair agent
(SWE-Lego-Qwen3-8B on SWE-bench Lite, in a reproduction of its OpenHands training scaffold) and
tests its reliability, content, invariance across actors, and agreement with executed branches.

- Manuscript: [`paper/main.tex`](paper/main.tex) (journal version) and
  [`paper/arxiv/main.tex`](paper/arxiv/main.tex) (conference/arXiv version); every number is a
  macro generated from the run artefacts (`paper/generated/`).
- Preregistration: hypotheses H1a–H3 fixed on 2026-11-20 ([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md));
  post hoc controls fixed before computation in
  [docs/PREREG_ADDENDUM_2026-12-05.md](docs/PREREG_ADDENDUM_2026-12-05.md).
- Complete record of the runs, deviations D1–D16, bugs and interruptions:
  [docs/STUDY_3DAY.md](docs/STUDY_3DAY.md).
- The host scripts that ran everything: [`veritas-ops/`](veritas-ops/README.md).
- The original design for SWE-rebench-V2 (not what was run; kept for the record):
  [docs/README_original_design.md](docs/README_original_design.md).

This README is the **runbook for the v4 study**: it takes a machine with nothing installed to the
paper's numbers. Run every command from the repository root unless it says otherwise.

---

## 1. What the study uses

| Input | Source | Pinned revision |
|---|---|---|
| Tasks | `SWE-bench/SWE-bench_Lite`, split `test` (300 tasks) | `b0dde1093fe417d83b7184254edf8199c1f0dff5`; file sha256 `a7cab520…bb49ca` |
| Task environments | `swebench/sweb.eval.x86_64.<instance>:latest` (Docker Hub), one per task | as published |
| Actor 1 (acts and scores) | `Lego-X/SWE-Lego-Qwen3-8B` | `00f37992485b78e9579a2674161d512781aee21e` (`veritas-ops/actor1.sha256`) |
| Actor 2 (cross-family scorer) | `Qwen/Qwen2.5-Coder-14B-Instruct` | `aedcc2d42b622764e023cf882b6652e646b95671` |
| Actor 3 (actor 1's base model) | `Qwen/Qwen3-8B` | `b968826d9c46dd6066d109eabc6255188de91218` |

| Run directory (`runs/`) | Config | What it holds |
|---|---|---|
| `actor1-lite-v4` | `configs/swe_bench_lite_v4.yaml` | the study: 291 rollouts, 573 checkpoints, labels, features, 240 RQ2 branches, analyses |
| `actor1-lite-v4-scorer` | `configs/swe_bench_lite_v4_scorer.yaml` | actor 1's measurement variants (retest, order, format, paraphrase, placebos, ladder) |
| `actor3-qwen3-8b-lite-v4` | `configs/swe_bench_lite_v4_actor3.yaml` | actor 3's cross-labels and variants |
| `actor2-qwen25coder14b-lite-v4` | `configs/swe_bench_lite_v4_actor2.yaml` | actor 2's cross-labels |
| `actor1-lite3d-nf4xml-v2` | `configs/swe_bench_lite_3day_v2.yaml` | the pilot (simpler harness, NF4), reported in the appendix |

`runs/` is not in git (about 270 MB of JSON plus Docker snapshot images). The archived copy and its
checksums: see §8.

## 2. Machine

| | Used for the paper | Minimum |
|---|---|---|
| GPU | RTX 5080, 16 GB (one model server at a time) | 16 GB NVIDIA, compute capability ≥ 8.9 for FP8 |
| RAM | 30 GB for WSL | 32 GB |
| CPU | 32 threads | 8 (task containers run on the CPU: 2 CPUs each, 3 in parallel) |
| Disk | ~600 GB (task images ~390 GB, snapshots, models 61 GB) | 700 GB; an SSD makes container starts much faster |
| OS | Windows 11 + WSL2 Ubuntu 24.04, Docker engine inside Ubuntu | Linux x86-64 |

Measured wall time on that machine: gold validation 36 min, collection 14 h, labels 11 h, RQ2
branches 9 h, actor-1 variants about 24 h, features 2 h, actor-3 labels 11 h, actor-2 labels 14 h;
analyses minutes.

## 3. Install

```bash
# system: NVIDIA driver (on WSL2: the Windows driver only), Docker, git, uv
curl -fsSL https://get.docker.com | sh && sudo usermod -aG docker "$USER"   # log out and in
sudo apt-get install -y git tmux curl
curl -LsSf https://astral.sh/uv/install.sh | sh                           # new shell afterwards

git clone https://github.com/Abidur-Rahman-01/VERITAS.git && cd VERITAS
UV_PROJECT_ENVIRONMENT=$HOME/.venvs/veritas uv sync --extra dev --extra gpu --extra data --extra paper
export PATH=$HOME/.venvs/veritas/bin:$PATH
pytest -q           # all pass; one test is skipped unless the SWE-rebench-V2 dataset is fetched

# vLLM in its own environment (the version the study used)
uv venv --python 3.12 $HOME/.venvs/pilot-vllm
VIRTUAL_ENV=$HOME/.venvs/pilot-vllm uv pip install vllm==0.32.0
```

The tests must run with the environment's `bin/` on `PATH`: the local test sandbox calls `python`
and `pytest` from the shell. Without a C/C++ compiler vLLM cannot build FlashInfer kernels;
`veritas-ops/serve_vllm_v4.sh` therefore uses the Triton attention backend and the PyTorch sampler.

## 4. Data, models and images

```bash
python -m veritas fetch-data --config configs/swe_bench_lite_v4.yaml   # data/raw/swe_bench_lite.jsonl

mkdir -p ~/models && cd ~/models
hf download Lego-X/SWE-Lego-Qwen3-8B --revision 00f37992485b78e9579a2674161d512781aee21e --local-dir SWE-Lego-Qwen3-8B
hf download Qwen/Qwen3-8B --revision b968826d9c46dd6066d109eabc6255188de91218 --local-dir Qwen3-8B
hf download Qwen/Qwen2.5-Coder-14B-Instruct --revision aedcc2d42b622764e023cf882b6652e646b95671 --local-dir Qwen2.5-Coder-14B-Instruct
(cd SWE-Lego-Qwen3-8B && sha256sum -c ~/VERITAS/veritas-ops/actor1.sha256)
cd -
# vLLM reads a "shadow" directory: symlinked weights, integer max_position_embeddings, and for
# Qwen3-8B actor 1's YaRN rope scaling (so actors 1 and 3 differ only in the SWE fine-tuning)
python veritas-ops/make_vllm_shadow.py ~/models/SWE-Lego-Qwen3-8B ~/models/SWE-Lego-Qwen3-8B-vllm
python veritas-ops/make_vllm_shadow.py ~/models/Qwen3-8B ~/models/Qwen3-8B-vllm \
    --rope-from ~/models/SWE-Lego-Qwen3-8B/config.json

python -m veritas prepare --config configs/swe_bench_lite_v4.yaml       # runs/actor1-lite-v4/tasks.jsonl
python - <<'EOF' | xargs -n1 docker pull -q                               # ~300 images, ~390 GB
import json
for line in open("runs/actor1-lite-v4/tasks.jsonl"):
    print(json.loads(line)["image"])
EOF
```

`hf` comes with the `data` extra. Docker Hub rate-limits anonymous pulls: `docker login` first,
or use `veritas-ops/pull_missing.sh`, which retries and stops before a disk fills.

**Paths.** The configs expect the models at `/home/user/models/...` (`server.model_path`) and
the scripts expect the repository at `/mnt/d/2110001/VERITAS` (`veritas-ops/README.md`). Change
them before the first phase: a run directory refuses a changed configuration (its digest is
stored in `config.json`), so a changed config needs a new `study_id`.

## 5. Run the study

```bash
tmux new-session -d -s v4 "bash veritas-ops/pipeline_v4.sh >> ~/veritas-logs/v4.log 2>&1"
tail -f ~/veritas-logs/v4.log
```

`pipeline_v4.sh [start_step]` runs 21 resumable steps, grouped by the model server they need
(only one fits on the GPU):

| Steps | Server | Phases |
|---|---|---|
| 1–10 | vLLM, actor 1 (FP8) | prepare, validate-gold, split, collect (291 rollouts, max 100 turns), label (AEV_LL for every family subset and item), self-judge, memorization, verifier, validate (RQ2: 30 checkpoints × NONE/TOP/BOTTOM/ALL × 2 seeds), actor-1 variants |
| 11–13 | HF server, actor 1 (NF4) | hidden-state features, train (RQ3 predictors), report |
| 14–15 | vLLM, actor 3 | actor-3 cross-label (H1c) and format variant |
| 16 | HF server, actor 2 (NF4) | actor-2 cross-label (H1c) |
| 17–21 | none | final report, analyze, paper tables and figures, extended analyses, macros |

After a reboot, `bash veritas-ops/resume_v4.sh` repairs torn JSONL tails, verifies the hash-chained
ledgers and restarts at the right step. Never run two pipelines on one run directory.

The harness: `agent.profile: openhands` reproduces SWE-Lego's OpenHands-0.53 CodeAct training
format (system prompt, tools, observation format, truncation), with observation masking at
36,864 tokens and a 49,152-token context (`docs/STUDY_3DAY.md` §16 lists every choice and the
diagnostics behind it).

## 6. Post hoc controls (preregistration addendum of 2026-12-05)

```bash
tmux new-session -d -s n "bash veritas-ops/pipeline_n.sh >> ~/veritas-logs/n.log 2>&1"
```

| Step | Server | What | New files |
|---|---|---|---|
| 1 | vLLM actor 1 | N2 gold-location ladder (L0–L3 cards, scored singly) | `actor1-lite-v4-scorer/variants/actor1-lite-v4/ladder/` |
| 2 | vLLM actor 1 | N1 placebo in the alternative format; second placebo draw | `.../placebo_crosstask_format/`, `.../placebo_crosstask_2/` |
| 3 | vLLM actor 1 | N3 GOLD_HINT / WRONG_HINT branches (120) | `actor1-lite-v4/validate_controls.jsonl` |
| 4 | vLLM actor 1 | G2 pilot checkpoints re-scored on the v4 engine | `actor1-lite3d-nf4xml-v2-fp8scorer/` |
| 5 | vLLM actor 3 | N2 ladder with the identical cards | `actor3-qwen3-8b-lite-v4/variants/actor1-lite-v4/ladder/` |
| 6 | vLLM actor 3 | G3 paraphrase variant | `actor3-qwen3-8b-lite-v4/variants/actor1-lite-v4/paraphrase/` |

`python scripts/ladder_dryrun.py configs/swe_bench_lite_v4_scorer.yaml runs/actor1-lite-v4 OUT.json`
builds the ladder cards without scoring them.

## 7. Analyses and the paper

```bash
python -m veritas.extended --config configs/swe_bench_lite_v4.yaml \
  --actor actor2=runs/actor2-qwen25coder14b-lite-v4 actor3=runs/actor3-qwen3-8b-lite-v4 \
  --scorer actor1=runs/actor1-lite-v4-scorer actor3=runs/actor3-qwen3-8b-lite-v4 \
  --pilot runs/actor1-lite3d-nf4xml-v2 \
  --pilot-fp8 runs/actor1-lite3d-nf4xml-v2-fp8scorer/variants/actor1-lite3d-nf4xml-v2/standard
bash paper/build.sh       # macros, tables, figures; checks every macro used is defined; PDF if tectonic is installed
```

`analysis/report.md` (preregistered RQ1–RQ3), `analysis/offline.md` (exact offline policy
evaluation) and `analysis/extended.md` (reliability, placebos, noise floor, the post hoc analyses
C1–C9 and N1–N6) are the human-readable outputs. `python -m veritas.macros --config CONFIG`
writes every number the paper quotes as a LaTeX macro, each preceded by a comment naming its
source key; nothing in the paper is typed by hand.

## 8. Archive

`runs_manifest.sha256` (repository root) lists every file of the archived run directories with its
SHA-256; `sha256sum -c runs_manifest.sha256` from the repository root verifies a restored `runs/`.
`scripts/archive_runs.sh` builds the archive (one `tar.gz` per run directory, the manifest and a
README) for deposit on Zenodo; the DOI goes into the paper's data-availability statement once the
deposit is made. Docker snapshot images of the checkpoints (about 4 GB each) are not archived;
everything needed to recompute every number from the labels onwards is.

## 9. Code map

| Module | Role |
|---|---|
| `cli.py`, `study.py` | phases; resumable units recorded in a hash-chained ledger (`ledger.py`) |
| `tasks.py`, `datafetch.py`, `sandbox.py`, `grading.py`, `swebench_eval.py` | tasks, Docker workspaces, hidden-test grading |
| `agent.py`, `openhands.py`, `tools.py` | the repair agent in the OpenHands-0.53 format |
| `producers.py`, `evidence.py`, `policies.py` | evidence families F1–F6, the common packet renderer, delivery policies |
| `refset.py`, `aev.py` | references in the actor's edit format; AEV_LL, subsets, Shapley attribution |
| `variants.py`, `ladder.py` | measurement variants (retest, order, format, paraphrase, placebos) and the gold-location ladder |
| `backend.py`, `hfserver.py` | vLLM and HF model access (scores, generations, hidden states) |
| `features.py`, `probe.py`, `offline.py` | RQ3 predictors and exact offline policy evaluation |
| `analysis.py`, `extended.py`, `stats.py` | preregistered analyses; post hoc analyses; clustered bootstrap |
| `paper.py`, `macros.py` | tables, figures and LaTeX macros |

## 10. Licence and responsible use

No licence file has been added to the repository yet; choose one before the public release.
Task data and models keep their own licences (SWE-bench Lite: MIT; SWE-Lego and Qwen models:
Apache-2.0). Task containers run with `--network none`.
