#!/bin/bash
# Build the manuscript from the runs' artefacts (run inside WSL, from anywhere):
#   bash paper/build.sh
# 1. copies generated tables/figures of the Lite run, 2. regenerates number macros for both
# datasets (\v... Lite, \s... SWE-smith; placeholders while SWE-smith is pending) and the deviation
# table, 3. checks that every number macro used in main.tex is defined, 4. compiles with tectonic
# if it is installed.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
CFG=configs/swe_bench_lite_v3.yaml
SMITH_CFG=configs/swe_smith_3day.yaml
PY=${PY:-$HOME/.venvs/veritas/bin/python}
export PATH=$HOME/.local/bin:$PATH
cd "$REPO"
run_dir() { "$PY" -c "from veritas.config import load_config; print(load_config('$1').run_dir)"; }
RUN=$(run_dir "$CFG")
SMITH_RUN=$(run_dir "$SMITH_CFG")
GEN="$HERE/generated"
mkdir -p "$GEN"
cp "$RUN"/analysis/paper/tables.tex "$GEN/"
if [ -f "$RUN/analysis/paper/tables_ext.tex" ]; then
  cp "$RUN/analysis/paper/tables_ext.tex" "$GEN/"
else
  : > "$GEN/tables_ext.tex"
fi
cp "$RUN"/analysis/paper/*.pdf "$GEN/" 2>/dev/null || true
"$PY" -m veritas.macros --config "$CFG" --out "$GEN/numbers.tex"
if [ -f "$SMITH_RUN/analysis/report.json" ]; then
  "$PY" -m veritas.macros --config "$SMITH_CFG" --prefix s --out "$GEN/numbers_smith.tex"
else
  "$PY" -m veritas.macros --config "$CFG" --prefix s --blank --out "$GEN/numbers_smith.tex" >/dev/null
  echo "SWE-smith results not available yet: its macros are placeholders"
fi
"$PY" "$HERE/deviations.py" docs/STUDY_3DAY.md "$GEN/deviations.tex"
used=$(grep -oE '\\[vs][A-Z][A-Za-z]*' "$HERE/main.tex" | cut -c2- | sort -u)
defined=$(cat "$GEN/numbers.tex" "$GEN/numbers_smith.tex" | grep -oE 'newcommand\{\\[vs][A-Za-z]*\}' \
          | cut -d'\' -f2 | tr -d '}' | sort -u)
undef=$(comm -23 <(echo "$used") <(echo "$defined"))
if [ -n "$undef" ]; then echo "UNDEFINED MACROS: $undef"; exit 1; fi
echo "all $(echo "$used" | wc -l) number macros used in main.tex are defined"
pending=$(cat "$GEN/numbers.tex" "$GEN/numbers_smith.tex" | grep '??' \
          | grep -oE 'newcommand\{\\[vs][A-Za-z]*' | cut -d'\' -f2 | sort -u \
          | comm -12 - <(echo "$used") | wc -l)
echo "values still pending (render as ??): $pending"
if command -v tectonic >/dev/null; then
  (cd "$HERE" && tectonic -X compile main.tex) && echo "PDF: $HERE/main.pdf"
else
  echo "tectonic not installed: LaTeX sources are ready in $HERE"
fi
