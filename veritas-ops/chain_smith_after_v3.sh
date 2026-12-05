#!/bin/bash
# One-off (2026-11-25): append the SWE-smith launch to the running pipeline_v3.sh (append-only is
# safe for a running bash script), start the SWE-smith image-pull waiter, and check all scripts.
set -u
OPS=/mnt/d/2110001/veritas-ops
LOG=$HOME/veritas-logs
if ! grep -q "SWE-smith pipeline launched" "$OPS/pipeline_v3.sh"; then
  cat >> "$OPS/pipeline_v3.sh" <<'EOF'
# Chain (2026-11-25, user-confirmed): SWE-smith starts after v3; it waits for this script's lock.
tmux new-session -d -s smith "bash /mnt/d/2110001/veritas-ops/pipeline_smith.sh 0 >> $LOG/smith.log 2>&1"
say "SWE-smith pipeline launched"
EOF
fi
tail -3 "$OPS/pipeline_v3.sh"
for f in pipeline_v3.sh resume_v3.sh pipeline_smith.sh pull_smith.sh; do
  bash -n "$OPS/$f" && echo "$f syntax ok"
  if grep -q $'\r' "$OPS/$f"; then echo "$f HAS CRLF"; fi
done
if ! tmux has-session -t pullsmith 2>/dev/null; then
  tmux new-session -d -s pullsmith "bash $OPS/pull_smith.sh >> $LOG/pull_smith.log 2>&1"
fi
sleep 2
tmux ls
tail -1 "$LOG/pull_smith.log"
grep -E "\[v3\] (BEGIN|END)" "$LOG/v3.log" | tail -2 | cut -c1-120
