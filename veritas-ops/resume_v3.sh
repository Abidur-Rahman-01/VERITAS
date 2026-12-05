#!/bin/bash
# Resume the v3 pipeline after any interruption (power cut, reboot). Safe to run at any time:
# repairs torn JSONL tails, verifies every ledger hash chain (stops on real corruption), removes
# dead task containers, and restarts pipeline_v3.sh at the step that was running (finished units
# inside a step are skipped). Run from Windows:  wsl -d Ubuntu -e bash /mnt/d/2110001/veritas-ops/resume_v3.sh
set -u
LOG=$HOME/veritas-logs
OPS=/mnt/d/2110001/veritas-ops
REPO=/mnt/d/2110001/VERITAS
PY=$HOME/.venvs/veritas/bin/python
say() { echo "$(date -Is) [resume-v3] $*" | tee -a "$LOG/resume.log"; }
mkdir -p "$LOG"
if tmux has-session -t v3 2>/dev/null || tmux has-session -t smith 2>/dev/null; then
  say "a pipeline is already running"; exit 0
fi
if ! grep -q "PULL DONE" "$LOG/pull_smith.log" 2>/dev/null && ! tmux has-session -t pullsmith 2>/dev/null; then
  tmux new-session -d -s pullsmith "bash $OPS/pull_smith.sh >> $LOG/pull_smith.log 2>&1"
  say "SWE-smith image pull (re)started"
fi
cd "$REPO"
"$PY" - <<'EOF' >> "$LOG/resume.log" 2>&1 || { say "LEDGER CORRUPT: not resuming (see resume.log)"; exit 1; }
import glob, sys
from veritas.ledger import Ledger
from veritas.util import repair_torn_tail
bad = False
for run in ["runs/actor1-lite-v3", "runs/actor1-lite-v3-scorer", "runs/actor1-swesmith-nf4xml-v1",
            "runs/actor2-qwen25coder14b-lite3d-v1", "runs/actor3-qwen3-8b-lite3d-v1"]:
    for path in glob.glob(f"{run}/**/*.jsonl", recursive=True):
        moved = repair_torn_tail(path)
        if moved:
            print(f"repaired torn tail of {path} -> {moved}")
    try:
        Ledger(f"{run}/ledger.jsonl").verify()
        print(f"{run}: ledger verified")
    except FileNotFoundError:
        pass
    except Exception as exc:
        print(f"{run}: {exc}"); bad = True
sys.exit(1 if bad else 0)
EOF
docker ps -aq --filter "name=veritas" | xargs -r docker rm -f >/dev/null 2>&1
if grep -q "V3 DONE" "$LOG/v3.log" 2>/dev/null; then
  if grep -q "SMITH DONE" "$LOG/smith.log" 2>/dev/null; then say "all pipelines done"; exit 0; fi
  sstep=$(grep -E "\[smith\] BEGIN [0-9]+ " "$LOG/smith.log" 2>/dev/null | tail -1 | sed -E 's/.*BEGIN ([0-9]+) .*/\1/')
  echo "---- resume smith from ${sstep:-0} $(date -Is)" >> "$LOG/smith.log"
  tmux new-session -d -s smith "bash $OPS/pipeline_smith.sh ${sstep:-0} >> $LOG/smith.log 2>&1"
  say "SWE-smith resumed at step ${sstep:-0}"; exit 0
fi
# Re-run the step that was running: the last BEGIN without a matching clean END.
last=$(grep -E "\[v3\] BEGIN [0-9]+ " "$LOG/v3.log" 2>/dev/null | tail -1 | sed -E 's/.*BEGIN ([0-9]+) .*/\1/')
start=${last:-1}
echo "---- resume v3 from $start $(date -Is)" >> "$LOG/v3.log"
tmux new-session -d -s v3 "bash $OPS/pipeline_v3.sh $start >> $LOG/v3.log 2>&1"
say "v3 resumed at step $start"
