#!/bin/bash
# Start named tmux jobs from setup_jobs.sh, each logging to ~/veritas-logs/<job>.log.
# Usage: launch.sh job [job ...]
OPS=/mnt/d/2110001/veritas-ops
mkdir -p "$HOME/veritas-logs"
for f in "$OPS"/*.sh; do sed -i 's/\r$//' "$f"; chmod +x "$f"; done
for job in "$@"; do
  tmux kill-session -t "$job" 2>/dev/null
  tmux new-session -d -s "$job" "$OPS/setup_jobs.sh $job > $HOME/veritas-logs/$job.log 2>&1"
done
tmux ls
