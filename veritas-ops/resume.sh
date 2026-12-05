#!/bin/bash
# Resume the v2 study after any interruption (power cut, reboot, sleep). Safe to run at any time:
#  1. repairs a torn last line in every run-dir JSONL (power cut mid-append; that unit re-runs),
#  2. verifies every ledger hash chain (stops, loudly, on real corruption: never auto-"fixes" it),
#  3. removes dead task containers,
#  4. restarts the main pipeline at the step that was running (phases skip finished units),
#     or, once the main pipeline is done, the top-up pipeline.
# Validation's time cap is shortened so the run still ends before DEADLINE.
set -u
LOG=$HOME/veritas-logs
OPS=/mnt/d/2110001/veritas-ops
REPO=/mnt/d/2110001/VERITAS
PY=$HOME/.venvs/veritas/bin/python
C1=configs/swe_bench_lite_3day_v2.yaml
DEADLINE=${DEADLINE:-2026-11-25T09:00:00+06:00}
say() { echo "$(date -Is) [resume] $*" | tee -a "$LOG/resume.log"; }
mkdir -p "$LOG"

if tmux has-session -t pipe3d 2>/dev/null || tmux has-session -t topup 2>/dev/null    || tmux has-session -t ext 2>/dev/null || tmux has-session -t smith 2>/dev/null; then
  say "a pipeline session is already running; nothing to do"; exit 0
fi

cd "$REPO"
"$PY" - <<'EOF' >> "$LOG/resume.log" 2>&1 || { say "LEDGER CORRUPT: not resuming (see resume.log)"; exit 1; }
import glob, sys
from veritas.ledger import Ledger
from veritas.util import repair_torn_tail
bad = False
for run in ["runs/actor1-lite3d-nf4xml-v2", "runs/actor2-qwen25coder14b-lite3d-v1",
            "runs/actor3-qwen3-8b-lite3d-v1", "runs/actor1-lite3d-nf4xml-v2-scorer",
            "runs/actor1-swesmith-nf4xml-v1"]:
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

# Step to resume: the step after the last one that ended cleanly in the current v2 campaign,
# never below the floor in $LOG/v2.floor (e.g. 4 = do not re-run collection here).
section=$(sed -n '/^==== v2 from 0/,$p' "$LOG/pipe3d.log")
# SWE-smith image pulls (independent of the GPU pipelines; waits for the Lite collection itself).
if ! grep -q "PULL DONE" "$LOG/pull_smith.log" 2>/dev/null && ! tmux has-session -t pullsmith 2>/dev/null; then
  tmux new-session -d -s pullsmith "bash $OPS/pull_smith.sh >> $LOG/pull_smith.log 2>&1"
  say "SWE-smith image pull (re)started"
fi
last_step() {  # last cleanly ended step number of a pipeline log, for tag $2
  grep "\[$2\] END" "$1" 2>/dev/null | grep -E "rc=(0|124|137)$" | tail -1 | sed -E 's/.*END ([0-9]+) .*/\1/'
}
if grep -q "EXT DONE" "$LOG/ext.log" 2>/dev/null; then
  if grep -q "SMITH DONE" "$LOG/smith.log" 2>/dev/null; then say "all pipelines done"; exit 0; fi
  sstart=$(last_step "$LOG/smith.log" smith); sstart=${sstart:-0}
  echo "---- resume smith from $sstart $(date -Is)" >> "$LOG/smith.log"
  tmux new-session -d -s smith "bash $OPS/pipeline_smith.sh $sstart >> $LOG/smith.log 2>&1"
  say "SWE-smith pipeline resumed at step $sstart"; exit 0
fi
if grep "\[topup\]" "$LOG/topup.log" 2>/dev/null | tail -1 | grep -q "TOPUP DONE"; then
  # Measurement-validity extension (pipeline_ext.sh): restart at the last cleanly ended step.
  estep=$(grep "\[ext\] END" "$LOG/ext.log" 2>/dev/null | grep -E "rc=0$" | tail -1 | sed -E 's/.*END ([0-9]+) .*/\1/')
  if grep -q "EXT DONE" "$LOG/ext.log" 2>/dev/null; then say "extension already done"; exit 0; fi
  estart=${estep:-1}
  echo "---- resume ext from $estart $(date -Is)" >> "$LOG/ext.log"
  tmux new-session -d -s ext "bash $OPS/pipeline_ext.sh $estart >> $LOG/ext.log 2>&1"
  say "extension resumed at step $estart"; exit 0
fi
if echo "$section" | grep -q "\[pipeline\] PIPELINE DONE"; then
  say "main pipeline done; starting the top-up pipeline"
  tstep=$(grep "\[topup\] END" "$LOG/topup.log" 2>/dev/null | grep -E "rc=(0|124|137)$" | tail -1 \
          | sed -E 's/.*END ([0-9]+) .*/\1/')
  tstart=${tstep:-1}
  echo "---- resume topup from $tstart $(date -Is)" >> "$LOG/topup.log"
  tmux new-session -d -s topup "bash $OPS/pipeline_topup.sh $tstart >> $LOG/topup.log 2>&1"
  say "top-up resumed at step $tstart"; exit 0
fi
last=$(echo "$section" | grep "\[pipeline\] END" | grep -E "rc=(0|124|137)$" | tail -1 \
       | sed -E 's/.*END ([0-9]+) .*/\1/')
start=${last:-0}  # re-run the last finished step: cheap (done units are skipped) and safe
floor=$(cat "$LOG/v2.floor" 2>/dev/null || echo 0)
[ "$start" -lt "$floor" ] && start=$floor
hours_left=$(( ( $(date -d "$DEADLINE" +%s) - $(date +%s) ) / 3600 - 2 ))
vh=14; [ "$hours_left" -lt 14 ] && vh=$hours_left; [ "$vh" -lt 1 ] && vh=1
echo "==== v2 resume from $start $(date -Is) (validate cap ${vh}h)" >> "$LOG/pipe3d.log"
tmux new-session -d -s pipe3d \
  "C1=$C1 VALIDATE_HOURS=$vh bash $OPS/pipeline3d.sh $start >> $LOG/pipe3d.log 2>&1"
say "main pipeline resumed at step $start (validate cap ${vh}h)"
