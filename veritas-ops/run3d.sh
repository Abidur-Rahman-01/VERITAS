#!/bin/bash
# 3-day VERITAS run (configs/swe_bench_lite_3day.yaml). Run inside WSL Ubuntu.
# Usage: run3d.sh serve [config]          start the model server (foreground)
#        run3d.sh phase NAME WORKERS [config] [extra args...]
#        run3d.sh tmux SESSION ARGS...    run "run3d.sh ARGS..." in a detached tmux session
set -u
export PATH="$HOME/.local/bin:$PATH"
export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/veritas"
export PYTHONUNBUFFERED=1
REPO=/mnt/d/2110001/VERITAS
LOG="$HOME/veritas-logs"
mkdir -p "$LOG"
cd "$REPO"
PY="$UV_PROJECT_ENVIRONMENT/bin/python"
CFG_DEFAULT=configs/swe_bench_lite_3day.yaml

case "$1" in
  serve)
    exec "$PY" -m veritas serve --config "${2:-$CFG_DEFAULT}"
    ;;
  phase)
    name=$2; workers=$3; cfg=${4:-$CFG_DEFAULT}; shift 4 2>/dev/null || shift $#
    echo "$(date -Is) START $name workers=$workers cfg=$cfg $*"
    if [ "$name" = prepare ] || [ "$name" = analyze ]; then
      "$PY" -m veritas "$name" --config "$cfg" "$@"
    else
      "$PY" -m veritas "$name" --config "$cfg" --workers "$workers" "$@"
    fi
    echo "$(date -Is) END $name rc=$?"
    ;;
  tmux)
    session=$2; shift 2
    tmux kill-session -t "$session" 2>/dev/null
    tmux new-session -d -s "$session" "bash /mnt/d/2110001/veritas-ops/run3d.sh $* >> $LOG/$session.log 2>&1"
    tmux ls
    ;;
esac
