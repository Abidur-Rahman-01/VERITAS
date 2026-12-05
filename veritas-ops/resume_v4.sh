#!/bin/bash
# Resume the v4 pipeline after any interruption (power cut, reboot). Safe to run at any time:
# repairs torn JSONL tails, verifies every ledger hash chain (stops on real corruption), removes
# dead task containers, and restarts pipeline_v4.sh at the step that was running (finished units
# inside a step are skipped; the right model server is started by the pipeline itself).
# Run from Windows:  wsl -d Ubuntu -e bash /mnt/d/2110001/veritas-ops/resume_v4.sh
set -u
LOG=$HOME/veritas-logs
OPS=/mnt/d/2110001/veritas-ops
REPO=/mnt/d/2110001/VERITAS
PY=$HOME/.venvs/veritas/bin/python
say() { echo "$(date -Is) [resume-v4] $*" | tee -a "$LOG/resume.log"; }
mkdir -p "$LOG"
if tmux has-session -t =v4 2>/dev/null; then say "the v4 pipeline is already running"; exit 0; fi
if grep -q "V4 DONE" "$LOG/v4.log" 2>/dev/null; then say "v4 already done"; exit 0; fi
cd "$REPO"
"$PY" - <<'EOF' >> "$LOG/resume.log" 2>&1 || { say "LEDGER CORRUPT: not resuming (see resume.log)"; exit 1; }
import glob, sys
from veritas.ledger import Ledger
from veritas.util import repair_torn_tail
bad = False
for run in ["runs/actor1-lite-v4", "runs/actor1-lite-v4-scorer",
            "runs/actor2-qwen25coder14b-lite-v4", "runs/actor3-qwen3-8b-lite-v4"]:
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
names=$(docker ps -a --format '{{.Names}}' | grep -E '^veritas-[0-9a-f]{16}$')
[ -n "$names" ] && docker rm -f $names >/dev/null 2>&1
last=$(grep -E "\[v4\] BEGIN [0-9]+ " "$LOG/v4.log" 2>/dev/null | tail -1 | sed -E 's/.*BEGIN ([0-9]+) .*/\1/')
start=${last:-1}
echo "---- resume v4 from $start $(date -Is)" >> "$LOG/v4.log"
tmux new-session -d -s v4 "bash $OPS/pipeline_v4.sh $start >> $LOG/v4.log 2>&1"
say "v4 resumed at step $start"
# The auto-resume supervisor (restarts after an ABORT, at most 3 times per step).
tmux has-session -t =v4sup 2>/dev/null || tmux new-session -d -s v4sup "bash $OPS/supervise_v4.sh"
say "supervisor running"
