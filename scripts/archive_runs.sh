#!/bin/bash
# Archive the run directories the paper is computed from, for deposit on Zenodo (fix plan A2).
#   bash scripts/archive_runs.sh OUT_DIR
# Writes OUT_DIR/<run>.tar.gz for each run directory below and runs_manifest.sha256 (one line per
# archived file, "sha256  runs/<run>/<path>", sorted) both into OUT_DIR and into the repository
# root, so `sha256sum -c runs_manifest.sha256` verifies a restored runs/ against the commit.
# Docker snapshot images are not files of the run directories and are not archived.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:?usage: archive_runs.sh OUT_DIR}
RUNS=(actor1-lite-v4 actor1-lite-v4-scorer actor3-qwen3-8b-lite-v4 actor2-qwen25coder14b-lite-v4
      actor1-lite3d-nf4xml-v2 actor1-lite3d-nf4xml-v2-scorer actor1-lite3d-nf4xml-v2-fp8scorer)
mkdir -p "$OUT"
cd "$REPO"
: > "$OUT/runs_manifest.sha256"
for r in "${RUNS[@]}"; do
  [ -d "runs/$r" ] || { echo "skip (absent): runs/$r"; continue; }
  find "runs/$r" -type f -print0 | sort -z | xargs -0 sha256sum >> "$OUT/runs_manifest.sha256"
  tar -czf "$OUT/$r.tar.gz" -C runs "$r"
  echo "archived runs/$r ($(du -sh "$OUT/$r.tar.gz" | cut -f1))"
done
cp "$OUT/runs_manifest.sha256" "$REPO/runs_manifest.sha256"
cat > "$OUT/README.txt" <<EOF
VERITAS run artefacts (SWE-bench Lite v4 study, its measurement variants, cross-actor labels,
and the pilot). Source code: https://github.com/Abidur-Rahman-01/VERITAS at commit
$(git rev-parse HEAD). Extract each archive into runs/ of a clone, then verify with
  sha256sum -c runs_manifest.sha256
Files: $(wc -l < "$OUT/runs_manifest.sha256") (listed in runs_manifest.sha256).
EOF
echo "manifest: $(wc -l < "$OUT/runs_manifest.sha256") files"
