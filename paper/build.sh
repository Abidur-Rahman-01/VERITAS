#!/bin/bash
# Build the manuscript from the runs' artefacts (run inside WSL, from anywhere):
#   bash paper/build.sh
# 1. copies generated tables/figures of the Lite v4 run, 2. regenerates number macros
# (\v... Lite v4; \p... the v2 pilot on the legacy harness; \s... SWE-smith, placeholders while it
# is pending) and the deviation table, 3. checks that every number macro used in main.tex is
# defined, 4. compiles with tectonic if it is installed.
# Until v4's `veritas analyze` step (pipeline_v4.sh step 18) has run, the \v... macros are
# PROVISIONAL: RQ1/RQ2 computed in memory by paper/provisional.py, everything else renders as ??.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
CFG=configs/swe_bench_lite_v4.yaml
PILOT_CFG=configs/swe_bench_lite_3day_v2.yaml
SMITH_CFG=configs/swe_smith_3day.yaml
PY=${PY:-$HOME/.venvs/veritas/bin/python}
export PATH=$HOME/.local/bin:$PATH
cd "$REPO"
run_dir() { "$PY" -c "from veritas.config import load_config; print(load_config('$1').run_dir)"; }
RUN=$(run_dir "$CFG")
SMITH_RUN=$(run_dir "$SMITH_CFG")
GEN="$HERE/generated"
mkdir -p "$GEN"
rm -f "$GEN"/fig*.pdf
if [ -f "$RUN/analysis/paper/tables.tex" ]; then
  cp "$RUN/analysis/paper/tables.tex" "$GEN/"
else
  echo "% pending: $RUN/analysis/paper/tables.tex does not exist yet" > "$GEN/tables.tex"
  echo "WARNING: v4 tables not generated yet (pipeline_v4.sh steps 17-19)"
fi
if [ -f "$RUN/analysis/paper/tables_ext.tex" ]; then
  cp "$RUN/analysis/paper/tables_ext.tex" "$GEN/"
else
  : > "$GEN/tables_ext.tex"
fi
cp "$RUN"/analysis/paper/*.pdf "$GEN/" 2>/dev/null || true
if [ -f "$RUN/analysis/report.json" ]; then
  "$PY" -m veritas.macros --config "$CFG" --out "$GEN/numbers.tex"
  echo '\newcommand{\vProvisional}{no}' >> "$GEN/numbers.tex"
else
  "$PY" "$HERE/provisional.py" --config "$CFG" --out "$GEN/numbers.tex"
  echo "WARNING: v4 numbers are PROVISIONAL (no $RUN/analysis/report.json yet)"
fi
"$PY" -m veritas.macros --config "$PILOT_CFG" --prefix p --out "$GEN/numbers_pilot.tex"
if [ -f "$SMITH_RUN/analysis/report.json" ]; then
  "$PY" -m veritas.macros --config "$SMITH_CFG" --prefix s --out "$GEN/numbers_smith.tex"
else
  "$PY" -m veritas.macros --config "$PILOT_CFG" --prefix s --blank --out "$GEN/numbers_smith.tex" >/dev/null
  echo "SWE-smith results not available yet: its macros are placeholders"
fi
"$PY" "$HERE/deviations.py" docs/STUDY_3DAY.md "$GEN/deviations.tex"
ALL_NUM=("$GEN/numbers.tex" "$GEN/numbers_smith.tex" "$GEN/numbers_pilot.tex")
used=$(grep -oE '\\[vsp][A-Z][A-Za-z]*' "$HERE/main.tex" | cut -c2- | sort -u)
defined=$(cat "${ALL_NUM[@]}" | grep -oE 'newcommand\{\\[vsp][A-Za-z]*\}' \
          | cut -d'\' -f2 | tr -d '}' | sort -u)
undef=$(comm -23 <(echo "$used") <(echo "$defined"))
if [ -n "$undef" ]; then echo "UNDEFINED MACROS: $undef"; exit 1; fi
echo "all $(echo "$used" | wc -l) number macros used in main.tex are defined"
pending=$(cat "${ALL_NUM[@]}" | grep '??' \
          | grep -oE 'newcommand\{\\[vsp][A-Za-z]*' | cut -d'\' -f2 | sort -u \
          | comm -12 - <(echo "$used") | wc -l)
echo "values still pending (render as ??): $pending"
if command -v tectonic >/dev/null; then
  (cd "$HERE" && tectonic -X compile main.tex) && echo "PDF: $HERE/main.pdf"
else
  echo "tectonic not installed: LaTeX sources are ready in $HERE"
fi
