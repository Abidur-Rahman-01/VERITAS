#!/bin/bash
# Retry the actor-2 cross-label units that timed out in step 16 (two long checkpoints queued on
# the single HF server exceeded the 900 s client timeout). One worker gives each request the
# server alone. Finished units are skipped. Then the pipeline resumes at step 17.
set -u
LOG=$HOME/veritas-logs
REPO=/mnt/d/2110001/VERITAS
PY=$HOME/.venvs/veritas/bin/python
C2=configs/swe_bench_lite_v4_actor2.yaml
cd "$REPO"
say() { echo "$(date -Is) [retry-a2] $*" | tee -a "$LOG/v4.log"; }
: > "$LOG/serve3d.log"
tmux new-session -d -s serve3d "env PYTHONUNBUFFERED=1 $PY -m veritas serve --config $C2 >> $LOG/serve3d.log 2>&1"
for i in $(seq 1 60); do
  curl -s -m 5 localhost:8765/info | grep -q "Qwen2.5-Coder-14B" && break; sleep 10
done
curl -s -m 5 localhost:8765/info | grep -q "Qwen2.5-Coder-14B" || { say "server failed"; exit 1; }
say "server up; retrying failed actor-2 units with 1 worker"
"$PY" -m veritas cross-label --config "$C2" --source runs/actor1-lite-v4 --workers 1
say "retry rc=$?"
tmux kill-session -t =serve3d
say "RETRY DONE"
