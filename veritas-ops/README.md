# veritas-ops: the host scripts that ran the VERITAS studies

These are the shell and Python scripts that drove every run on the GPU host (Windows 11 + WSL2
Ubuntu, RTX 5080 16 GB, 30 GB WSL RAM, Docker engine inside Ubuntu). They are committed **exactly as
they ran** so that the record is complete. That is why they hard-code that host's paths:

| Path in the scripts | Meaning | Change it to |
|---|---|---|
| `/mnt/d/2110001/VERITAS` (`REPO`) | this repository | your clone |
| `/mnt/d/2110001/veritas-ops` (`OPS`) | this folder (it lived next to the repository) | `$REPO/veritas-ops` |
| `/home/user/models/...` | model weights (see below) | your model directory |
| `$HOME/.venvs/veritas` | the `uv` environment of this repository (`uv sync --extra paper`) | yours |
| `$HOME/.venvs/pilot-vllm` | a separate venv with vLLM 0.32 (`serve_vllm_v4.sh`) | yours |
| `$HOME/veritas-logs` | logs and lock files | any directory |

Every pipeline is resumable: each phase skips the units its run's ledger marks done, and one
pipeline at a time may write to a run directory (they take a `flock`).

## The v4 study (the paper's main run)

1. `serve_vllm_v4.sh`: actor 1 (or, with `MODEL=... NAME=actor3`, actor 3) on vLLM, FP8 weights
   and FP8 KV cache, Triton attention, 10 GiB CPU KV offload. Reads a *shadow* model directory
   (`SWE-Lego-Qwen3-8B-vllm`, `Qwen3-8B-vllm`) whose `config.json` has an integer
   `max_position_embeddings` and, for Qwen3-8B, actor 1's YaRN rope scaling.
2. `pipeline_v4.sh [step]`: steps 1–21 (prepare, gold, split, collect, label, self-judge,
   memorization, verifier, validate = RQ2 branches, actor-1 variants, features on the HF NF4 server,
   train, report, actor-3 cross-label and format variant, actor-2 cross-label, final report,
   analyze, paper, extended, macros). Log: `~/veritas-logs/v4.log`.
3. `resume_v4.sh` after a reboot (repairs torn JSONL tails, verifies the ledger, restarts at the
   right step); `supervise_v4.sh` restarted it automatically after an abort.
4. `retry_a2.sh`: the actor-2 cross-label retry with one worker (documented in
   `docs/STUDY_3DAY.md`).

## The post hoc controls (fix plan §13; `docs/PREREG_ADDENDUM_2026-12-05.md`)

`pipeline_n.sh [step]`: N2 ladder (actor 1), N1 placebo × format and the second placebo draw,
N3 GOLD_HINT / WRONG_HINT branches, G2 (pilot re-scored on the v4 engine), then on actor 3 the
ladder with the identical cards and G3 (paraphrase). Log: `~/veritas-logs/n.log`.
`../scripts/ladder_dryrun.py` builds the ladder cards without scoring them.

## Earlier runs (pilot and smoke tests)

`pipeline3d.sh`, `pipeline_topup.sh`, `pipeline_ext.sh`, `resume.sh` (v1/v2 pilot on the HF NF4
server with the XML tool-call template); `pipeline_v3.sh`, `resume_v3.sh`; `pipeline_smith.sh`,
`chain_smith_after_v3.sh`, `pull_smith.sh` (SWE-smith, prepared, never run to completion);
`launch.sh`, `setup_jobs.sh`, `run3d.sh` (first jobs).

## Model and image downloads

- `actor1.sha256`: SHA-256 of the actor-1 weight shards (Lego-X/SWE-Lego-Qwen3-8B @ 00f3799).
- `dl_actor2.sh`, `dl_actor3.sh`: resumable, hash-verified downloads of Qwen2.5-Coder-14B-Instruct
  and Qwen3-8B.
- `fetch_image.py`, `pull_missing.sh`: Docker Hub pulls of the SWE-bench Lite images with
  anonymous tokens and retries (Docker Hub rate-limits anonymous pulls).

## Diagnostics (read-only checks used while building the harness)

`check_template.py` (chat rendering vs SWE-Lego's training turns), `check_vllm_score.py` (vLLM
scoring vs HF), `check_features.py`, `check_random.py`, `coverage.py`, `excluded.py`, `bench.py`,
`repro_*.py`, `review_audit.py`, `rq2_peek.py`, `show_result.py`, `make_smoke.py`,
`smoke_downstream.sh`.
