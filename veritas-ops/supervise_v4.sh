#!/bin/bash
# Auto-resume the v4 pipeline after an ABORT (e.g. a transient unit_error from a dropped model
# server connection). A rerun skips finished units and retries only failed ones. At most
# MAX_RETRIES resumes per step; after that it stops and leaves the abort for a human.
# Start: tmux new-session -d -s v4sup "bash /mnt/d/2110001/veritas-ops/supervise_v4.sh"
LOG=$HOME/veritas-logs
OPS=/mnt/d/2110001/veritas-ops
MAX_RETRIES=${MAX_RETRIES:-3}
say() { echo "$(date -Is) [supervise-v4] $*" | tee -a "$LOG/supervise.log"; }
declare -A tries
say "started"
while true; do
  sleep 60
  grep -q "V4 DONE" "$LOG/v4.log" && { say "v4 done; exiting"; exit 0; }
  tmux has-session -t =v4 2>/dev/null && continue
  line=$(grep -E "\[v4\] ABORT: step [0-9]+" "$LOG/v4.log" | tail -1)
  [ -z "$line" ] && { say "v4 session gone without ABORT or DONE; resuming"; }
  step=$(echo "$line" | sed -nE 's/.*ABORT: step ([0-9]+).*/\1/p')
  step=${step:-unknown}
  tries[$step]=$(( ${tries[$step]:-0} + 1 ))
  if [ "${tries[$step]}" -gt "$MAX_RETRIES" ]; then
    say "step $step aborted ${MAX_RETRIES} times; giving up"; exit 1
  fi
  say "resume attempt ${tries[$step]} for step $step (last: $line)"
  sleep 120  # let a restarting model server settle
  bash "$OPS/resume_v4.sh"
done
