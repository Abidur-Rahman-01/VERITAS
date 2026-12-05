#!/bin/bash
# Top-up of the v2 study to every gold-valid SWE-bench Lite task, run after pipeline3d.sh.
# Waits for pipeline3d.sh to release its lock, and starts only if that pipeline finished cleanly.
# Same config and study_id (same weights, precision, prompts, producers): the new tasks are
# collected with the same 3 workers, then every per-unit phase labels only what is new; train,
# the offline report and analyze are recomputed on the whole set (final results).
#   T1 gold retry (tasks whose image arrived)   T2 split --extend   T3 collect (rest + new)
#   T4 label  T5 self-judge  T6 memorization  T7 verifier (SHERLOC-style, P2)  T8 train
#   T9 report (actor 1 only) -> swap to actor 2 -> T10 cross-label (new checkpoints) -> swap back
#   T11 report with H1c [FINAL]  T12 analyze [FINAL]
# Usage: pipeline_topup.sh [start_step]
set -u
REPO=/mnt/d/2110001/VERITAS
LOG=$HOME/veritas-logs
PY=$HOME/.venvs/veritas/bin/python
C1=${C1:-configs/swe_bench_lite_3day_v2.yaml}
C2=configs/swe_bench_lite_3day_actor2.yaml
A2=runs/actor2-qwen25coder14b-lite3d-v1
TOPUP_HOURS=${TOPUP_HOURS:-12}
WAIT_IMAGES_MIN=${WAIT_IMAGES_MIN:-120}
START=${1:-1}
export PYTHONUNBUFFERED=1
cd "$REPO"

say() { echo "$(date -Is) [topup] $*"; }
v() { "$PY" -m veritas "$@"; }
off() { "$PY" -m veritas.offline "$@"; }
cleanup_containers() { docker ps -aq --filter "name=veritas" | xargs -r docker rm -f >/dev/null 2>&1; }
model_name() { sed -n 's/^ *model_path: *//p' "$1" | xargs basename; }
server() {  # server CONFIG : (re)start the model server and wait until it serves this model
  tmux kill-session -t serve3d 2>/dev/null; sleep 5
  : > "$LOG/serve3d.log"
  tmux new-session -d -s serve3d "env PYTHONUNBUFFERED=1 $PY -m veritas serve --config $1 >> $LOG/serve3d.log 2>&1"
  for _ in $(seq 1 240); do
    curl -s -m 5 http://127.0.0.1:8765/info | grep -q "$(model_name "$1")" && { say "server up: $1"; return 0; }
    sleep 5
  done
  say "server failed to start: $1"; tail -20 "$LOG/serve3d.log"; return 1
}
phase() {  # phase STEP NAME CMD... : run one step if STEP >= START; abort on failure
  local step=$1 name=$2; shift 2
  if [ "$step" -lt "$START" ]; then say "skip $step $name"; return 0; fi
  say "BEGIN $step $name: $*"
  "$@"; local rc=$?
  say "END $step $name rc=$rc"
  if [ "$rc" -ne 0 ] && [ "$rc" -ne 124 ] && ! { [ "$rc" -eq 137 ] && [ "$name" = collect ]; }; then
    say "ABORT: step $step $name failed (rc=$rc)"; exit 1
  fi
}

exec 9>"$LOG/pipeline3d.lock"
say "waiting for pipeline3d.sh to release the lock"
flock 9
# Only continue after a clean main pipeline (its last status line must be PIPELINE DONE).
last=$(grep "\[pipeline\]" "$LOG/pipe3d.log" | tail -1)
if [ "$START" -le 1 ] && ! echo "$last" | grep -q "PIPELINE DONE"; then
  say "main pipeline did not finish cleanly (last: $last); not starting"; exit 1
fi
# Give the image download a bounded wait; whatever is still missing stays excluded (and reported).
for _ in $(seq 1 "$WAIT_IMAGES_MIN"); do
  tail -1 "$LOG/pull2.log" | grep -qE "ALL IMAGES PRESENT|STOP" && break
  tmux has-session -t pull2 2>/dev/null || break
  sleep 60
done
say "images: $(tail -1 "$LOG/pull2.log")"

curl -s -m 5 http://127.0.0.1:8765/info | grep -q "$(model_name "$C1")" || server "$C1" || exit 1
phase 1 load-images  python3 /mnt/d/2110001/veritas-ops/fetch_image.py --load-only $(cat "$LOG/missing2.txt")
phase 1 gold-retry   v validate-gold --config "$C1" --workers 6 --retry-infrastructure
phase 2 split-extend v split --config "$C1" --extend
phase 3 collect      timeout -k 300 --signal=INT "${TOPUP_HOURS}h" "$PY" -m veritas collect --config "$C1" --workers 3
cleanup_containers
phase 4 label        v label --config "$C1" --workers 2
phase 5 self-judge   off --config "$C1" self-judge
phase 6 memorization off --config "$C1" memorization
phase 7 verifier     off --config "$C1" verifier
phase 8 train        v train --config "$C1"
phase 9 report       off --config "$C1" report
if [ "$START" -le 10 ]; then server "$C2" || exit 1; fi
R1=runs/$(sed -n 's/^study_id: *//p' "$C1")
phase 10 cross-label  v cross-label --config "$C2" --source "$R1" --workers 2
if [ "$START" -le 11 ]; then server "$C1" || exit 1; fi
phase 11 report-h1c  off --config "$C1" report --other "$A2"
phase 12 analyze     v analyze --config "$C1" --other "$A2"
phase 13 paper       "$PY" -m veritas.paper --config "$C1"
say "TOPUP DONE: final results in $R1/analysis/"
