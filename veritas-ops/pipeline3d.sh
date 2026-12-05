#!/bin/bash
# Sequential 3-day pipeline (one phase at a time: the run ledger is hash-chained and must have a
# single writer). Order = value per GPU-hour, so the core results land first:
#   gold -> split -> collect (time-capped) -> label -> self-judge -> memorization -> train ->
#   offline report [RESULT 1] -> validate (AEV_RO, time-capped) [RESULT 2] -> swap to actor 2
#   (after its weights are verified) -> cross-label -> swap back -> final report, analyze, paper
# Usage: pipeline3d.sh [start_step]   (steps are numbered below; resumable: phases skip done units)
set -u
OPS=/mnt/d/2110001/veritas-ops
REPO=/mnt/d/2110001/VERITAS
LOG=$HOME/veritas-logs
PY=$HOME/.venvs/veritas/bin/python
C1=${C1:-configs/swe_bench_lite_3day.yaml}
C2=configs/swe_bench_lite_3day_actor2.yaml
R1=runs/$(sed -n "s/^study_id: *//p" $REPO/$C1)
COLLECT_HOURS=${COLLECT_HOURS:-9}
VALIDATE_HOURS=${VALIDATE_HOURS:-14}
START=${1:-0}
export PYTHONUNBUFFERED=1
cd "$REPO"

say() { echo "$(date -Is) [pipeline] $*"; }
cleanup_containers() { docker ps -aq --filter "name=veritas" | xargs -r docker rm -f >/dev/null 2>&1; }
server() {  # server CONFIG : (re)start the model server and wait until it serves
  tmux kill-session -t serve3d 2>/dev/null; sleep 5
  : > "$LOG/serve3d.log"
  tmux new-session -d -s serve3d "env PYTHONUNBUFFERED=1 $PY -m veritas serve --config $1 >> $LOG/serve3d.log 2>&1"
  for _ in $(seq 1 240); do curl -s -m 5 http://127.0.0.1:8765/info | grep -q "$(sed -n 's/^ *model_path: *//p' $1 | xargs basename)" && { say "server up: $1"; return 0; }; sleep 5; done
  say "server failed to start: $1"; tail -20 "$LOG/serve3d.log"; return 1
}
phase() {  # phase STEP NAME CMD... : run one step if STEP >= START; abort the pipeline on failure
  local step=$1 name=$2; shift 2
  if [ "$step" -lt "$START" ]; then say "skip $step $name"; return 0; fi
  say "BEGIN $step $name: $*"
  "$@"; local rc=$?
  say "END $step $name rc=$rc"
  # 124 = stopped by its time cap; 137 = killed at the cap (collect/validate keep what finished).
  if [ "$rc" -ne 0 ] && [ "$rc" -ne 124 ] && ! { [ "$rc" -eq 137 ] && [[ "$name" =~ ^(collect|validate)$ ]]; }; then say "ABORT: step $step $name failed (rc=$rc)"; exit 1; fi
}
v() { "$PY" -m veritas "$@"; }
off() { "$PY" -m veritas.offline "$@"; }

exec 9>"$LOG/pipeline3d.lock"
flock -n 9 || { echo "another pipeline3d is running"; exit 1; }
curl -s -m 5 http://127.0.0.1:8765/info | grep -q SWE-Lego || server "$C1" || exit 1

phase 0 prepare       v prepare --config $C1

phase 1 gold          v validate-gold --config $C1 --workers 6
phase 2 split         v split --config $C1
phase 3 collect       timeout -k 300 --signal=INT ${COLLECT_HOURS}h "$PY" -m veritas collect --config $C1 --workers 3
cleanup_containers
phase 4 label         v label --config $C1 --workers 2
phase 5 self-judge    off --config $C1 self-judge
phase 6 memorization  off --config $C1 memorization
phase 6 verifier      off --config $C1 verifier
phase 7 train         v train --config $C1
phase 8 report1       off --config $C1 report
say "RESULT 1 ready: $R1/analysis/offline.json"
if [ "${STOP_AFTER:-99}" -le 8 ]; then say "STOP_AFTER=$STOP_AFTER: stopping"; exit 0; fi
# Validation needs only actor 1, so it runs before the swap to actor 2 (whose weights may still be
# downloading; the swap waits for dl_actor2.sh to report all shards sha256-verified).
phase 9 validate      timeout -k 300 --signal=INT ${VALIDATE_HOURS}h "$PY" -m veritas validate --config $C1 --workers 4
cleanup_containers
phase 10 report2      off --config $C1 report
say "RESULT 2 ready (RQ2 validation; H1c pending)"
if [ "$START" -le 11 ]; then
  for _ in $(seq 1 720); do grep -q "DL_OK actor2" "$LOG/dl_actor2.log" 2>/dev/null && break; sleep 60; done
  grep -q "DL_OK actor2" "$LOG/dl_actor2.log" || { say "ABORT: actor-2 weights not verified"; exit 1; }
  server "$C2" || exit 1
fi
phase 11 cross-label  v cross-label --config $C2 --source $R1 --workers 2
if [ "$START" -le 12 ]; then server "$C1" || exit 1; fi
phase 12 report3      off --config $C1 report --other runs/actor2-qwen25coder14b-lite3d-v1
phase 13 analyze      v analyze --config $C1 --other runs/actor2-qwen25coder14b-lite3d-v1
phase 14 paper        "$PY" -m veritas.paper --config $C1
rm -rf "$R1/analysis_main" && cp -r "$R1/analysis" "$R1/analysis_main"  # frozen main-pipeline results
say "PIPELINE DONE"
