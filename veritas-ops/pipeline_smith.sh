#!/bin/bash
# Second dataset: SWE-smith (configs/swe_smith_3day.yaml), the same study design as the Lite v2
# study plus the measurement-validity variants. Starts after pipeline_v3.sh (Lite v3) has finished.
#   S0 images (pull_smith.sh must have finished)  S1 build tasks  S2 prepare  S3 gold  S4 split
#   S5 collect  S6 label  S7 self-judge  S8 memorization  S9 verifier  S10 train  S11 report
#   S12 validate (20 checkpoints x 4 arms x 2 seeds, time-capped)
#   S13 actor-1 variants (standard/edit tokens, format, cross-task placebo)
#   S14 actor 2 cross-label  S15 actor 3 cross-label  S16 report  S17 analyze  S18 paper
#   S19 extended  S20 macros
# Usage: pipeline_smith.sh [start_step]
set -u
REPO=/mnt/d/2110001/VERITAS
LOG=$HOME/veritas-logs
PY=$HOME/.venvs/veritas/bin/python
C1=configs/swe_smith_3day.yaml
C2=configs/swe_bench_lite_3day_actor2.yaml
C3=configs/swe_bench_lite_3day_actor3.yaml
S1C=configs/swe_bench_lite_v3_scorer.yaml
R1=runs/actor1-swesmith-nf4xml-v1
A2=runs/actor2-qwen25coder14b-lite3d-v1
A3=runs/actor3-qwen3-8b-lite3d-v1
SC1=runs/actor1-lite-v3-scorer
REPOS="click jinja python-pptx python-docx deepdiff parso patsy pypika glom marshmallow"
COLLECT_HOURS=${COLLECT_HOURS:-10}
VALIDATE_HOURS=${VALIDATE_HOURS:-8}
START=${1:-0}
export PYTHONUNBUFFERED=1 PATH=$HOME/.venvs/veritas/bin:$PATH
cd "$REPO"

say() { echo "$(date -Is) [smith] $*"; }
v() { "$PY" -m veritas "$@"; }
model_path() { sed -n 's/^ *model_path: *//p' "$1" | head -1; }
serving() { curl -s -m 5 http://127.0.0.1:8765/info | grep -q "\"$(model_path "$1")\""; }
server() {
  if serving "$1"; then say "server already serving $1"; return 0; fi
  tmux kill-session -t serve3d 2>/dev/null; sleep 5
  : > "$LOG/serve3d.log"
  tmux new-session -d -s serve3d "env PYTHONUNBUFFERED=1 $PY -m veritas serve --config $1 >> $LOG/serve3d.log 2>&1"
  for _ in $(seq 1 240); do serving "$1" && { say "server up: $1"; return 0; }; sleep 5; done
  say "server failed to start: $1"; tail -20 "$LOG/serve3d.log"; return 1
}
cleanup_containers() { docker ps -aq --filter "name=veritas" | xargs -r docker rm -f >/dev/null 2>&1; }
phase() {
  local step=$1 name=$2; shift 2
  if [ "$step" -lt "$START" ]; then say "skip $step $name"; return 0; fi
  say "BEGIN $step $name: $*"
  "$@"; local rc=$?
  say "END $step $name rc=$rc"
  if [ "$rc" -ne 0 ] && [ "$rc" -ne 124 ] && ! { [ "$rc" -eq 137 ] && [[ "$name" =~ ^(collect|validate)$ ]]; }; then
    say "ABORT: step $step $name failed (rc=$rc)"; exit 1
  fi
}

exec 9>"$LOG/pipeline_v3.lock"
say "waiting for the Lite v3 pipeline (lock)"
flock 9
if [ "$START" -le 1 ] && ! grep -q "V3 DONE" "$LOG/v3.log" 2>/dev/null; then
  say "Lite v3 not finished; not starting"; exit 1
fi
if [ "$START" -le 1 ]; then
  for _ in $(seq 1 240); do grep -q "PULL DONE" "$LOG/pull_smith.log" 2>/dev/null && break; sleep 60; done
  grep -q "PULL DONE" "$LOG/pull_smith.log" || { say "SWE-smith images missing"; exit 1; }
fi
phase 1 build-tasks  "$PY" scripts/swesmith_prepare.py --per-repo 10 --repos $REPOS
phase 2 prepare      v prepare --config "$C1"
phase 3 gold         v validate-gold --config "$C1" --workers 6
phase 4 split        v split --config "$C1"
if [ "$START" -le 5 ]; then server "$C1" || exit 1; fi
phase 5 collect      timeout -k 300 --signal=INT "${COLLECT_HOURS}h" "$PY" -m veritas collect --config "$C1" --workers 3
cleanup_containers
if [ "$START" -le 6 ]; then server "$C1" || exit 1; fi
phase 6 label        v label --config "$C1" --workers 2
phase 7 self-judge   "$PY" -m veritas.offline --config "$C1" self-judge
phase 8 memorization "$PY" -m veritas.offline --config "$C1" memorization
phase 9 verifier     "$PY" -m veritas.offline --config "$C1" verifier
phase 10 train       v train --config "$C1"
phase 11 report      "$PY" -m veritas.offline --config "$C1" report
phase 12 validate    timeout -k 300 --signal=INT "${VALIDATE_HOURS}h" "$PY" -m veritas validate --config "$C1" --workers 4
cleanup_containers
phase 13 variants-actor1 v variant --config "$S1C" --source "$R1" --workers 2 \
  --variant standard format placebo_crosstask
if [ "$START" -le 14 ]; then server "$C2" || exit 1; fi
phase 14 cross-label-actor2 v cross-label --config "$C2" --source "$R1" --workers 2
if [ "$START" -le 15 ]; then server "$C3" || exit 1; fi
phase 15 cross-label-actor3 v cross-label --config "$C3" --source "$R1" --workers 2
if [ "$START" -le 16 ]; then server "$C1" || exit 1; fi
phase 16 report-final "$PY" -m veritas.offline --config "$C1" report --other "$A2" "$A3"
phase 17 analyze     v analyze --config "$C1" --other "$A2" "$A3"
phase 18 paper       "$PY" -m veritas.paper --config "$C1"
phase 19 extended    "$PY" -m veritas.extended --config "$C1" \
  --actor "actor2=$A2" "actor3=$A3" --scorer "actor1=$SC1"
phase 20 macros      "$PY" -m veritas.macros --config "$C1" --prefix s
say "SMITH DONE: $R1/analysis/{report,extended}.md"
