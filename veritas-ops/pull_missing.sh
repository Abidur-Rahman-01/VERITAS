#!/bin/bash
# Pull the SWE-bench Lite images that are not local, one at a time, alongside the experiment.
# Stops (never fills a disk) when D: or the WSL ext4 disk has < MIN_FREE_GB free.
set -u
LOG=$HOME/veritas-logs
RUN=/mnt/d/2110001/VERITAS/runs/actor1-lite3d-nf4xml-v2
MIN_FREE_GB=${MIN_FREE_GB:-60}
free_gb() { df -BG --output=avail "$1" | tail -1 | tr -dc 0-9; }
want() {
  python3 -c "
import json
for l in open('$RUN/tasks.jsonl'):
    t = json.loads(l)['instance_id']
    print('swebench/sweb.eval.x86_64.' + t.replace('__', '_1776_').lower() + ':latest')"
}
for round in $(seq 1 20); do
  docker images --format '{{.Repository}}:{{.Tag}}' | sort > "$LOG/have2.txt"
  want | sort | comm -23 - "$LOG/have2.txt" > "$LOG/missing2.txt"
  n=$(wc -l < "$LOG/missing2.txt")
  echo "$(date -Is) round=$round missing=$n D_free=$(free_gb /mnt/d)G ext4_free=$(free_gb /)G"
  [ "$n" -eq 0 ] && { echo "$(date -Is) ALL IMAGES PRESENT"; exit 0; }
  while read -r img; do
    for fs in /mnt/d /; do
      if [ "$(free_gb $fs)" -lt "$MIN_FREE_GB" ]; then
        echo "$(date -Is) STOP: $fs has < ${MIN_FREE_GB}G free"; exit 2
      fi
    done
    t0=$(date +%s)
    if timeout 2700 docker pull -q "$img" >/dev/null 2>"$LOG/pull2.err"; then
      echo "$(date -Is) ok   $img $(( $(date +%s) - t0 ))s"
    else
      echo "$(date -Is) FAIL $img rc=$? $(tail -c 200 "$LOG/pull2.err" | tr '\n' ' ')"
    fi
  done < "$LOG/missing2.txt"
  sleep 120
done
