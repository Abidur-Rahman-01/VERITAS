#!/bin/bash
# VERITAS v4: SWE-bench Lite with the harness rebuilt to the actor's training scaffold
# (configs/swe_bench_lite_v4.yaml; docs/STUDY_3DAY.md section 16).
# One writer per run directory; every phase skips finished units, so the script is resumable:
#   pipeline_v4.sh [start_step]        (resume_v4.sh picks the step after a reboot)
# The GPU holds one model server at a time; phases are grouped by the server they need.
#  vLLM actor 1 (FP8): 1 prepare 2 gold 3 split 4 collect 5 label 6 self-judge 7 memorization
#                      8 verifier 9 validate (RQ2) 10 actor-1 variants
#  HF actor 1 (NF4):  11 features (hidden states) 12 train 13 report
#  vLLM actor 3:      14 actor-3 cross-label 15 actor-3 format variant
#  HF actor 2 (NF4):  16 actor-2 cross-label
#  no GPU:            17 report with actors 2+3 18 analyze 19 paper 20 extended 21 macros
set -u
REPO=/mnt/d/2110001/VERITAS
OPS=/mnt/d/2110001/veritas-ops
LOG=$HOME/veritas-logs
PY=$HOME/.venvs/veritas/bin/python
C1=configs/swe_bench_lite_v4.yaml
S1=configs/swe_bench_lite_v4_scorer.yaml
C2=configs/swe_bench_lite_v4_actor2.yaml
C3=configs/swe_bench_lite_v4_actor3.yaml
R1=runs/actor1-lite-v4
SC1=runs/actor1-lite-v4-scorer
A2=runs/actor2-qwen25coder14b-lite-v4
A3=runs/actor3-qwen3-8b-lite-v4
COLLECT_HOURS=${COLLECT_HOURS:-40}
VALIDATE_HOURS=${VALIDATE_HOURS:-20}
COLLECT_WORKERS=${COLLECT_WORKERS:-3}
START=${1:-1}
export PYTHONUNBUFFERED=1 PATH=$HOME/.venvs/veritas/bin:$PATH
cd "$REPO"

say() { echo "$(date -Is) [v4] $*"; }
v() { "$PY" -m veritas "$@"; }
off() { "$PY" -m veritas.offline "$@"; }
cleanup_containers() {  # only task containers (veritas-<hex>), never snapshot images
  local names; names=$(docker ps -a --format '{{.Names}}' | grep -E '^veritas-[0-9a-f]{16}$')
  [ -n "$names" ] && docker rm -f $names >/dev/null 2>&1; return 0
}
stop_hf() { tmux kill-session -t serve3d 2>/dev/null; }
stop_vllm() { tmux kill-session -t vllm 2>/dev/null; }
vllm_serving() { curl -s -m 5 http://127.0.0.1:8000/v1/models | grep -q "\"id\":\"$1\""; }
vllm_up() {  # vllm_up MODEL_DIR NAME
  if vllm_serving "$2"; then say "vLLM already serving $2"; return 0; fi
  stop_vllm; stop_hf; sleep 10
  : > "$LOG/vllm_v4.log"
  tmux new-session -d -s vllm "MODEL=$1 NAME=$2 bash $OPS/serve_vllm_v4.sh fp8 49152 0.90 >> $LOG/vllm_v4.log 2>&1"
  for _ in $(seq 1 180); do vllm_serving "$2" && { say "vLLM up: $2"; return 0; }; sleep 5; done
  say "vLLM failed to start: $2"; tail -20 "$LOG/vllm_v4.log"; return 1
}
model_path() { sed -n 's/^ *model_path: *//p' "$1" | head -1; }
hf_serving() { curl -s -m 5 http://127.0.0.1:8765/info | grep -q "\"$(model_path "$1")\""; }
hf_up() {
  if hf_serving "$1"; then say "HF server already serving $1"; return 0; fi
  stop_hf; stop_vllm; sleep 10
  : > "$LOG/serve3d.log"
  tmux new-session -d -s serve3d "env PYTHONUNBUFFERED=1 $PY -m veritas serve --config $1 >> $LOG/serve3d.log 2>&1"
  for _ in $(seq 1 240); do hf_serving "$1" && { say "HF server up: $1"; return 0; }; sleep 5; done
  say "HF server failed to start: $1"; tail -20 "$LOG/serve3d.log"; return 1
}
phase() {  # phase STEP NAME CMD... ; 124/137 accepted only for the time-capped collect/validate
  local step=$1 name=$2; shift 2
  if [ "$step" -lt "$START" ]; then say "skip $step $name"; return 0; fi
  say "BEGIN $step $name: $*"
  "$@" | tee "$LOG/step_v4.out"; local rc=${PIPESTATUS[0]}
  # Some phases (cross-label) exit 0 with failed units: treat any "failed": N>0 as a failure.
  if [ "$rc" -eq 0 ] && ! [[ "$name" =~ ^(collect|validate)$ ]] \
     && grep -qE '"failed": [1-9]' "$LOG/step_v4.out"; then
    say "step $step $name reported failed units"; rc=3
  fi
  say "END $step $name rc=$rc"
  if [ "$rc" -ne 0 ] && ! { [[ "$name" =~ ^(collect|validate)$ ]] && [[ "$rc" =~ ^(124|137)$ ]]; }; then
    say "ABORT: step $step $name failed (rc=$rc)"; exit 1
  fi
}
group() { [ "$START" -le "$1" ]; }  # does the run still need a phase <= $1 of this group?

exec 9>"$LOG/pipeline_v4.lock"
flock -n 9 || { say "another v4 pipeline holds the lock"; exit 1; }

if group 10; then vllm_up /home/user/models/SWE-Lego-Qwen3-8B-vllm actor1 || exit 1; fi
phase 1 prepare      v prepare --config "$C1"
phase 2 gold         v validate-gold --config "$C1" --workers 6
phase 3 split        v split --config "$C1"
phase 4 collect      timeout -k 300 --signal=INT "${COLLECT_HOURS}h" "$PY" -m veritas collect --config "$C1" --workers "$COLLECT_WORKERS"
cleanup_containers
phase 5 label        v label --config "$C1" --workers 3
phase 6 self-judge   off --config "$C1" self-judge
phase 7 memorization off --config "$C1" memorization
phase 8 verifier     off --config "$C1" verifier
phase 9 validate     timeout -k 300 --signal=INT "${VALIDATE_HOURS}h" "$PY" -m veritas validate --config "$C1" --workers "$COLLECT_WORKERS"
cleanup_containers
phase 10 variants-actor1 v variant --config "$S1" --source "$R1" --workers 3 \
  --variant standard order format paraphrase placebo_crosstask placebo_length
if group 13; then hf_up "$C1" || exit 1; fi
phase 11 features    v features --config "$C1"
phase 12 train       v train --config "$C1"
phase 13 report      off --config "$C1" report
if group 15; then vllm_up /home/user/models/Qwen3-8B-vllm actor3 || exit 1; fi
phase 14 cross-label-actor3 v cross-label --config "$C3" --source "$R1" --workers 3
phase 15 variants-actor3 v variant --config "$C3" --source "$R1" --workers 3 --variant format
if group 16; then hf_up "$C2" || exit 1; fi
phase 16 cross-label-actor2 v cross-label --config "$C2" --source "$R1" --workers 2
stop_hf; stop_vllm
phase 17 report-final off --config "$C1" report --other "$A2" "$A3"
phase 18 analyze     v analyze --config "$C1" --other "$A2" "$A3"
phase 19 paper       "$PY" -m veritas.paper --config "$C1"
phase 20 extended    "$PY" -m veritas.extended --config "$C1" \
  --actor "actor2=$A2" "actor3=$A3" --scorer "actor1=$SC1" "actor3=$A3"
phase 21 macros      "$PY" -m veritas.macros --config "$C1"
say "V4 DONE: $R1/analysis/{report,extended}.md"
