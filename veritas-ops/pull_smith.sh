#!/bin/bash
# Pull the SWE-smith images for configs/swe_smith_3day.yaml, after the Lite v3 rerun has finished
# collecting (container start-up on the HDD is what pulls would slow down). Sequential, with
# retries; writes "PULL DONE" only when every image is present locally.
set -u
LOG=$HOME/veritas-logs
SEL=/mnt/d/2110001/VERITAS/data/swesmith/selection.json
say() { echo "$(date -Is) [pull-smith] $*"; }
say "waiting for the Lite v3 collection to end"
until grep -qE "\[v3\] (END 4 collect|V3 DONE)" "$LOG/v3.log" 2>/dev/null; do sleep 120; done
images=$(python3 -c "import json; print(' '.join(sorted({r['image'] for r in json.load(open('$SEL'))['repos'].values()})))")
say "images: $images"
for attempt in $(seq 1 30); do
  missing=""
  for img in $images; do docker image inspect "$img" >/dev/null 2>&1 || missing="$missing $img"; done
  if [ -z "$missing" ]; then say "PULL DONE ($(echo $images | wc -w) images)"; exit 0; fi
  say "attempt $attempt, missing:$missing"
  for img in $missing; do timeout 3600 docker pull -q "$img" || say "pull failed: $img"; done
  sleep 30
done
say "PULL FAILED after 30 attempts"; exit 1
