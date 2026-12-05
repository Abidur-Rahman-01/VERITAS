#!/bin/bash
# Measurement-validity extension of the v2 study (decided 2026-11-25, after Result 3; every
# analysis it feeds is labelled as added after the main results in docs/STUDY_3DAY.md §13).
# Waits for the top-up pipeline to finish cleanly, then:
#   E1 actor-1 variants: test-retest + edit-token AEV, reversed order, alternative format,
#      paraphrase, cross-task placebo, length placebo   (scorer study, own ledger)
#   E2 actor 3 (Qwen3-8B, base of actor 1): cross-label + format variant
#   E3 final report / analyze / paper with actors 2 and 3, then the extended analyses
# Usage: pipeline_ext.sh [start_step]   (every step skips finished units; safe to re-run)
set -u
REPO=/mnt/d/2110001/VERITAS
LOG=$HOME/veritas-logs
PY=$HOME/.venvs/veritas/bin/python
C1=configs/swe_bench_lite_3day_v2.yaml
S1=configs/swe_bench_lite_3day_v2_scorer.yaml
C3=configs/swe_bench_lite_3day_actor3.yaml
R1=runs/actor1-lite3d-nf4xml-v2
A2=runs/actor2-qwen25coder14b-lite3d-v1
A3=runs/actor3-qwen3-8b-lite3d-v1
SC1=runs/actor1-lite3d-nf4xml-v2-scorer
START=${1:-1}
export PYTHONUNBUFFERED=1 PATH=$HOME/.venvs/veritas/bin:$PATH
cd "$REPO"

say() { echo "$(date -Is) [ext] $*"; }
v() { "$PY" -m veritas "$@"; }
model_path() { sed -n 's/^ *model_path: *//p' "$1" | head -1; }
serving() { curl -s -m 5 http://127.0.0.1:8765/info | grep -q "\"$(model_path "$1")\""; }
server() {  # exact model_path match: "Qwen3-8B" is a suffix of "SWE-Lego-Qwen3-8B"
  if serving "$1"; then
    say "server already serving $1"; return 0
  fi
  tmux kill-session -t serve3d 2>/dev/null; sleep 5
  : > "$LOG/serve3d.log"
  tmux new-session -d -s serve3d "env PYTHONUNBUFFERED=1 $PY -m veritas serve --config $1 >> $LOG/serve3d.log 2>&1"
  for _ in $(seq 1 240); do
    serving "$1" && { say "server up: $1"; return 0; }
    sleep 5
  done
  say "server failed to start: $1"; tail -20 "$LOG/serve3d.log"; return 1
}
phase() {
  local step=$1 name=$2; shift 2
  if [ "$step" -lt "$START" ]; then say "skip $step $name"; return 0; fi
  say "BEGIN $step $name: $*"
  "$@"; local rc=$?
  say "END $step $name rc=$rc"
  if [ "$rc" -ne 0 ]; then say "ABORT: step $step $name failed (rc=$rc)"; exit 1; fi
}

exec 9>"$LOG/pipeline3d.lock"
say "waiting for the top-up pipeline (lock)"
flock 9
if ! grep "\[topup\]" "$LOG/topup.log" | tail -1 | grep -q "TOPUP DONE"; then
  say "top-up did not finish cleanly (last: $(grep '\[topup\]' "$LOG/topup.log" | tail -1)); not starting"
  exit 1
fi

if [ "$START" -le 1 ]; then server "$C1" || exit 1; fi
phase 1 variants-actor1 v variant --config "$S1" --source "$R1" --workers 2 \
  --variant standard order format paraphrase placebo_crosstask placebo_length

if [ "$START" -le 3 ]; then
  for _ in $(seq 1 360); do grep -q "DL_OK actor3" "$LOG/dl_actor3.log" && break; sleep 60; done
  grep -q "DL_OK actor3" "$LOG/dl_actor3.log" || { say "actor-3 weights not verified"; exit 1; }
  server "$C3" || exit 1
fi
phase 3 cross-label-actor3 v cross-label --config "$C3" --source "$R1" --workers 2
phase 4 variants-actor3 v variant --config "$C3" --source "$R1" --workers 2 --variant format
if [ "$START" -le 5 ]; then server "$C1" || exit 1; fi
phase 5 report      "$PY" -m veritas.offline --config "$C1" report --other "$A2" "$A3"
phase 6 analyze     v analyze --config "$C1" --other "$A2" "$A3"
phase 7 paper       "$PY" -m veritas.paper --config "$C1"
phase 8 extended    "$PY" -m veritas.extended --config "$C1" \
  --actor "actor2=$A2" "actor3=$A3" --scorer "actor1=$SC1" "actor3=$A3"
say "EXT DONE: $R1/analysis/{report,extended}.md"
# Chain: start the SWE-smith pipeline (it waits for this script to release the lock).
tmux new-session -d -s smith "bash /mnt/d/2110001/veritas-ops/pipeline_smith.sh 0 >> $LOG/smith.log 2>&1"
say "SWE-smith pipeline launched"
