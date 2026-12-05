#!/bin/bash
# Smoke test of the downstream phases on real data (scratch study runs/smoke-v1).
set -u
cd /mnt/d/2110001/VERITAS
PY=$HOME/.venvs/veritas/bin/python
C=/mnt/c/Users/USER/AppData/Local/Temp/claude/35a6fd50580744cf/9ddbd841-8308-456f-aac4-8f75233bb60b/scratchpad/smoke_v1.yaml; A=/mnt/c/Users/USER/AppData/Local/Temp/claude/35a6fd50580744cf/9ddbd841-8308-456f-aac4-8f75233bb60b/scratchpad/smoke_a2.yaml
step() { echo "$(date -Is) [smoke] BEGIN $1"; shift; "$@"; echo "$(date -Is) [smoke] END rc=$?"; }
step validate    $PY -m veritas validate --config $C --workers 2
step cross-label $PY -m veritas cross-label --config $A --source runs/smoke-v1 --workers 1
step report      $PY -m veritas.offline --config $C report --other runs/smoke-a2
step analyze     $PY -m veritas analyze --config $C --other runs/smoke-a2
step status      $PY -m veritas status --config $C
docker ps -aq --filter "name=veritas-smoke" | xargs -r docker rm -f
echo "$(date -Is) [smoke] DONE"
