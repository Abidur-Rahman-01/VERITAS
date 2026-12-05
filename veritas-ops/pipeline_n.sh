#!/bin/bash
# VERITAS v4 post hoc controls (fix plan §13; docs/PREREG_ADDENDUM_2026-12-05.md), on the frozen
# v4 checkpoints. Forward passes and 120 branches only; nothing of the original run is rewritten.
#   pipeline_n.sh [start_step]      (resumable: every phase skips finished units)
#  vLLM actor 1 (FP8): 1 N2 ladder  2 N1 placebo x format, second placebo draw
#                      3 N3 GOLD_HINT / WRONG_HINT branches  4 G2 pilot re-scored on FP8 vLLM
#  vLLM actor 3:       5 N2 ladder (identical cards)  6 G3 paraphrase variant
set -u
REPO=/mnt/d/2110001/VERITAS
OPS=/mnt/d/2110001/veritas-ops
LOG=$HOME/veritas-logs
PY=$HOME/.venvs/veritas/bin/python
C1=configs/swe_bench_lite_v4.yaml
S1=configs/swe_bench_lite_v4_scorer.yaml
C3=configs/swe_bench_lite_v4_actor3.yaml
G2=configs/swe_bench_lite_3day_v2_fp8scorer.yaml
R1=runs/actor1-lite-v4
PILOT=runs/actor1-lite3d-nf4xml-v2
CARDS=runs/actor1-lite-v4-scorer/variants/actor1-lite-v4/ladder
VALIDATE_HOURS=${VALIDATE_HOURS:-14}
WORKERS=${WORKERS:-3}
START=${1:-1}
export PYTHONUNBUFFERED=1 PATH=$HOME/.venvs/veritas/bin:$PATH
cd "$REPO"

say() { echo "$(date -Is) [n] $*"; }
v() { "$PY" -m veritas "$@"; }
cleanup_containers() {  # only task containers (veritas-<hex>), never snapshot images
  local names; names=$(docker ps -a --format '{{.Names}}' | grep -E '^veritas-[0-9a-f]{16}$')
  [ -n "$names" ] && docker rm -f $names >/dev/null 2>&1; return 0
}
stop_hf() { tmux kill-session -t =serve3d 2>/dev/null; }
stop_vllm() { tmux kill-session -t =vllm 2>/dev/null; }
vllm_serving() { curl -s -m 5 http://127.0.0.1:8000/v1/models | grep -q "\"id\":\"$1\""; }
vllm_up() {  # vllm_up MODEL_DIR NAME
  if vllm_serving "$2"; then say "vLLM already serving $2"; return 0; fi
  stop_vllm; stop_hf; sleep 10
  : > "$LOG/vllm_v4.log"
  tmux new-session -d -s vllm "MODEL=$1 NAME=$2 bash $OPS/serve_vllm_v4.sh fp8 49152 0.90 >> $LOG/vllm_v4.log 2>&1"
  for _ in $(seq 1 180); do vllm_serving "$2" && { say "vLLM up: $2"; return 0; }; sleep 5; done
  say "vLLM failed to start: $2"; tail -20 "$LOG/vllm_v4.log"; return 1
}
phase() {  # phase STEP NAME CMD... ; 124/137 accepted only for the time-capped branch step
  local step=$1 name=$2; shift 2
  if [ "$step" -lt "$START" ]; then say "skip $step $name"; return 0; fi
  say "BEGIN $step $name: $*"
  "$@" | tee "$LOG/step_n.out"; local rc=${PIPESTATUS[0]}
  if [ "$rc" -eq 0 ] && ! [[ "$name" =~ ^controls$ ]] \
     && grep -qE '"failed": [1-9]' "$LOG/step_n.out"; then
    say "step $step $name reported failed units"; rc=3
  fi
  say "END $step $name rc=$rc"
  if [ "$rc" -ne 0 ] && ! { [[ "$name" =~ ^controls$ ]] && [[ "$rc" =~ ^(124|137)$ ]]; }; then
    say "ABORT: step $step $name failed (rc=$rc)"; exit 1
  fi
}
group() { [ "$START" -le "$1" ]; }

exec 9>"$LOG/pipeline_n.lock"
flock -n 9 || { say "another pipeline_n holds the lock"; exit 1; }

if group 4; then vllm_up /home/user/models/SWE-Lego-Qwen3-8B-vllm actor1 || exit 1; fi
phase 1 ladder-actor1  v variant --config "$S1" --source "$R1" --workers "$WORKERS" --variant ladder
phase 2 n1-actor1      v variant --config "$S1" --source "$R1" --workers "$WORKERS" \
  --variant placebo_crosstask_format placebo_crosstask_2
phase 3 controls       timeout -k 300 --signal=INT "${VALIDATE_HOURS}h" "$PY" -m veritas \
  validate-controls --config "$C1" --cards "$CARDS" --workers "$WORKERS"
cleanup_containers
phase 4 g2-pilot-fp8   v variant --config "$G2" --source "$PILOT" --workers "$WORKERS" --variant standard
if group 6; then vllm_up /home/user/models/Qwen3-8B-vllm actor3 || exit 1; fi
phase 5 ladder-actor3  v variant --config "$C3" --source "$R1" --workers "$WORKERS" --variant ladder \
  --cards "$CARDS"
# G3 scores actor 1's paraphrase texts (copied cache), so both actors score identical texts.
if group 6; then
  mkdir -p runs/actor3-qwen3-8b-lite-v4/variants/_paraphrases
  cp -n runs/actor1-lite-v4-scorer/variants/_paraphrases/*.json runs/actor3-qwen3-8b-lite-v4/variants/_paraphrases/
fi
phase 6 g3-paraphrase  v variant --config "$C3" --source "$R1" --workers "$WORKERS" --variant paraphrase
stop_vllm
say "N DONE"
