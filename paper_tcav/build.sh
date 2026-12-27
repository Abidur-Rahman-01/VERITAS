#!/usr/bin/env bash
# Build the TCAV paper. Numbers: run `scripts/tcav_run.sh paper` first (writes generated/).
# Style: download the official ICML 2027 author kit (https://icml.cc/Conferences/2027/AuthorInstructions)
# and copy icml2027.sty, icml2027.bst and the files it ships with (algorithm.sty, algorithmic.sty,
# fancyhdr.sty if your TeX lacks them) into this folder. They are not redistributed here.
set -euo pipefail
cd "$(dirname "$0")"
for f in icml2027.sty icml2027.bst; do
  [ -f "$f" ] || { echo "missing $f: copy it from the ICML 2027 author kit (see the top of build.sh)"; exit 1; }
done
[ -f generated/macros.tex ] || echo "note: generated/macros.tex is missing; every number prints as ??"
pdflatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
bibtex main >/dev/null || true
pdflatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
pdflatex -interaction=nonstopmode -halt-on-error main.tex >/dev/null
grep -c "Citation.*undefined" main.log || true
echo "built paper_tcav/main.pdf"
