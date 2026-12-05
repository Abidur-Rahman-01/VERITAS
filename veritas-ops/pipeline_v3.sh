#!/bin/bash
# VERITAS v3: SWE-bench Lite rerun from the beginning (configs/swe_bench_lite_v3.yaml).
# One writer per run directory; every phase skips finished units, so the script is resumable:
#   pipeline_v3.sh [start_step]        (resume_v3.sh picks the step after a reboot)
#  1 prepare   2 gold   3 split   4 collect   5 label   6 self-judge   7 memorization
#  8 verifier  9 train 10 report (actor 1)    11 validate (branched rollouts, RQ2)
# 12 actor-1 variants (test-retest + edit tokens, order, format, paraphrase, 2 placebos)
# 13 actor 2 cross-label   14 actor 3 cross-label   15 actor 3 format variant
# 16 report with actors 2+3   17 analyze   18 paper bundle   19 extended analyses   20 macros
set -u
REPO=/mnt/d/2110001/VERITAS
LOG=$HOME/veritas-logs
PY=$HOME/.venvs/veritas/bin/python
C1=configs/swe_bench_lite_v3.yaml
S1=configs/swe_bench_lite_v3_scorer.yaml
C2=configs/swe_bench_lite_3day_actor2.yaml
C3=configs/swe_bench_lite_3day_actor3.yaml
R1=runs/actor1-lite-v3
SC1=runs/actor1-lite-v3-scorer
A2=runs/actor2-qwen25coder14b-lite3d-v1
A3=runs/actor3-qwen3-8b-lite3d-v1
COLLECT_HOURS=${COLLECT_HOURS:-24}
VALIDATE_HOURS=${VALIDATE_HOURS:-14}
START=${1:-1}
export PYTHONUNBUFFERED=1 PATH=$HOME/.venvs/veritas/bin:$PATH
cd "$REPO"

say() { echo "$(date -Is) [v3] $*"; }
v() { "$PY" -m veritas "$@"; }
off() { "$PY" -m veritas.offline "$@"; }
cleanup_containers() { docker ps -aq --filter "name=veritas" | xargs -r docker rm -f >/dev/null 2>&1; }
model_path() { sed -n 's/^ *model_path: *//p' "$1" | head -1; }
serving() { curl -s -m 5 http://127.0.0.1:8765/info | grep -q "\"$(model_path "$1")\""; }
server() {  # exact model_path match ("Qwen3-8B" is a suffix of "SWE-Lego-Qwen3-8B")
  if serving "$1"; then say "server already serving $1"; return 0; fi
  tmux kill-session -t serve3d 2>/dev/null; sleep 5
  : > "$LOG/serve3d.log"
  tmux new-session -d -s serve3d "env PYTHONUNBUFFERED=1 $PY -m veritas serve --config $1 >> $LOG/serve3d.log 2>&1"
  for _ in $(seq 1 240); do serving "$1" && { say "server up: $1"; return 0; }; sleep 5; done
  say "server failed to start: $1"; tail -20 "$LOG/serve3d.log"; return 1
}
phase() {  # phase STEP NAME CMD... ; 124/137 accepted only for the time-capped collect/validate
  local step=$1 name=$2; shift 2
  if [ "$step" -lt "$START" ]; then say "skip $step $name"; return 0; fi
  say "BEGIN $step $name: $*"
  "$@"; local rc=$?
  say "END $step $name rc=$rc"
  if [ "$rc" -ne 0 ] && ! { [[ "$name" =~ ^(collect|validate)$ ]] && [[ "$rc" =~ ^(124|137)$ ]]; }; then
    say "ABORT: step $step $name failed (rc=$rc)"; exit 1
  fi
}

exec 9>"$LOG/pipeline_v3.lock"
flock -n 9 || { say "another v3 pipeline holds the lock"; exit 1; }

if [ "$START" -le 11 ]; then server "$C1" || exit 1; fi
phase 1 prepare      v prepare --config "$C1"
phase 2 gold         v validate-gold --config "$C1" --workers 6
phase 3 split        v split --config "$C1"
phase 4 collect      timeout -k 300 --signal=INT "${COLLECT_HOURS}h" "$PY" -m veritas collect --config "$C1" --workers 3
cleanup_containers
phase 5 label        v label --config "$C1" --workers 2
phase 6 self-judge   off --config "$C1" self-judge
phase 7 memorization off --config "$C1" memorization
phase 8 verifier     off --config "$C1" verifier
phase 9 train        v train --config "$C1"
phase 10 report      off --config "$C1" report
phase 11 validate    timeout -k 300 --signal=INT "${VALIDATE_HOURS}h" "$PY" -m veritas validate --config "$C1" --workers 4
cleanup_containers
if [ "$START" -le 12 ]; then server "$C1" || exit 1; fi
phase 12 variants-actor1 v variant --config "$S1" --source "$R1" --workers 2 \
  --variant standard order format paraphrase placebo_crosstask placebo_length
if [ "$START" -le 13 ]; then server "$C2" || exit 1; fi
phase 13 cross-label-actor2 v cross-label --config "$C2" --source "$R1" --workers 2
if [ "$START" -le 15 ]; then server "$C3" || exit 1; fi
phase 14 cross-label-actor3 v cross-label --config "$C3" --source "$R1" --workers 2
phase 15 variants-actor3 v variant --config "$C3" --source "$R1" --workers 2 --variant format
if [ "$START" -le 16 ]; then server "$C1" || exit 1; fi
phase 16 report-final off --config "$C1" report --other "$A2" "$A3"
phase 17 analyze     v analyze --config "$C1" --other "$A2" "$A3"
phase 18 paper       "$PY" -m veritas.paper --config "$C1"
phase 19 extended    "$PY" -m veritas.extended --config "$C1" \
  --actor "actor2=$A2" "actor3=$A3" --scorer "actor1=$SC1" "actor3=$A3"
phase 20 macros      "$PY" -m veritas.macros --config "$C1"
say "V3 DONE: $R1/analysis/{report,extended}.md"
# Chain (2026-11-25, user-confirmed): SWE-smith starts after v3; it waits for this script's lock.
tmux new-session -d -s smith "bash /mnt/d/2110001/veritas-ops/pipeline_smith.sh 0 >> $LOG/smith.log 2>&1"
say "SWE-smith pipeline launched"
