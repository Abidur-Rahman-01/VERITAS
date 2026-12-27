#!/usr/bin/env bash
# TCAV runner for the GPU host: runs one stage end to end, unattended, in the preregistered order
# (docs/superpowers/specs/2026-12-28-tcav-preregistration-addendum.md, section 5).
#
#   scripts/tcav_run.sh smoke                # T4b, minutes
#   scripts/tcav_run.sh stage0               # T5-T6: base rate, twin yield, ladder gate
#   scripts/tcav_run.sh stage1               # T7-T8: A1 Stage 1, k-step, criterion check
#   scripts/tcav_run.sh t7                   # T9-T10: A1 selector, then end-to-end rollouts
#   scripts/tcav_run.sh agent qwen3coder30b  # T11: prepare, format gate, collect, Stage 1, T7
#   scripts/tcav_run.sh agent devstral
#   scripts/tcav_run.sh rebench              # T12: A1 on SWE-rebench-V2
#   scripts/tcav_run.sh paper                # T13: macros and tables from every finished report
#
# The matching vLLM server must already be running (README T3 / T11 step 3); the script checks its
# served name. Every phase is resumable, so after any stop, fix the cause and rerun the same
# command. A failed phase is retried twice (transient vLLM disconnects happened in v4), then the
# script stops. Gates stop the script with the reason; they are never skipped.
set -euo pipefail
cd "$(dirname "$0")/.."

ADDENDUM=docs/superpowers/specs/2026-12-28-tcav-preregistration-addendum.md
WORKERS_SAMPLE=${WORKERS_SAMPLE:-4}
WORKERS_DOCKER=${WORKERS_DOCKER:-2}
WORKERS_COLLECT=${WORKERS_COLLECT:-3}

log() { printf '\n[%s] %s\n' "$(date '+%F %T')" "$*"; }
die() { printf '\nSTOP: %s\n' "$*" >&2; exit 1; }

run() {  # run a command, retrying twice on failure
  local attempt
  for attempt in 1 2 3; do
    log "($attempt/3) $*"
    if "$@"; then return 0; fi
    sleep 30
  done
  die "failed three times: $*"
}

tcav() { run uv run python -m veritas.tcav "$@"; }
veritas() { run uv run veritas "$@"; }

json() {  # json FILE PYTHON_EXPR(d) -> prints the value
  uv run python -c "import json,sys; d=json.load(open(sys.argv[1])); print($2)" "$1"
}

need_server() {  # need_server SERVED_NAME
  curl -sf http://127.0.0.1:8000/v1/models | grep -q "\"$1\"" \
    || die "vLLM on port 8000 does not serve '$1' (README T3 / T11 step 3)"
}

need_addendum() {  # the preregistration must be committed before any condition is sampled
  [ -f "$ADDENDUM" ] || die "$ADDENDUM is missing"
  if grep -q 'Status: \*\*DRAFT' "$ADDENDUM"; then
    die "$ADDENDUM is still a DRAFT: review it, change the status line, commit it, then rerun"
  fi
  git diff --quiet -- "$ADDENDUM" && git ls-files --error-unmatch "$ADDENDUM" >/dev/null 2>&1 \
    || die "$ADDENDUM has uncommitted changes or is not committed"
}

pull_images() {  # pull_images RUN_DIR (base image of every task, retried until all succeed)
  local list="$1/images.txt"
  uv run python -c "import json,sys; print('\n'.join(sorted({json.loads(l)['image'] for l in open(sys.argv[1])})))" \
    "$1/tasks.jsonl" > "$list"
  log "pulling $(wc -l < "$list") images from $list"
  local round
  for round in 1 2 3 4 5; do
    if xargs -n1 -P4 docker pull -q < "$list" >/dev/null; then return 0; fi
    log "some pulls failed (round $round); retrying"
  done
  die "image pulls still failing after 5 rounds (Docker Hub limit? run docker login)"
}

stage1_phases() {  # stage1_phases CONFIG
  tcav preflight --config "$1"
  tcav relevance --config "$1" --workers "$WORKERS_DOCKER"
  tcav twins     --config "$1" --workers "$WORKERS_DOCKER"
  tcav sample    --config "$1" --workers "$WORKERS_SAMPLE"
  tcav kstep     --config "$1" --workers "$WORKERS_DOCKER"
  tcav report    --config "$1"
}

t7_phases() {  # t7_phases CONFIG TCAV_ID
  tcav train-selector --config "$1"
  local passed
  passed=$(json "runs/tcav/$2/selector/report.json" "d['acceptance']['passed']")
  [ "$passed" = "True" ] || die "selector acceptance failed for $2 (report it; T7 is not run, addendum section 3)"
  tcav evaluate --config "$1" --workers "$WORKERS_DOCKER"
  tcav report   --config "$1"
}

case "${1:-}" in
  smoke)
    need_server actor1
    tcav all --config configs/tcav/smoke_a1_lite.yaml --workers "$WORKERS_DOCKER"
    log "smoke done: runs/tcav/a1-lite-smoke/report.md"
    ;;

  stage0)
    need_server actor1
    need_addendum
    C=configs/tcav/stage0_a1_lite.yaml
    Y=configs/tcav/stage0_observed_yield.yaml
    tcav preflight --config $C
    tcav relevance --config $C --workers "$WORKERS_DOCKER"
    tcav twins     --config $C
    tcav sample    --config $C --workers "$WORKERS_SAMPLE"
    tcav report    --config $C
    tcav preflight --config $Y
    tcav relevance --config $Y --workers "$WORKERS_DOCKER"
    tcav twins     --config $Y --workers "$WORKERS_DOCKER"
    tcav report    --config $Y
    t1=$(json runs/tcav/a1-lite-stage0/report.json "d['T1_ladder']['supported']")
    yld=$(json runs/tcav/a1-lite-stage0-observed/report.json \
      "max(d['twin_yield'].get(f, {}).get('yield', 0) for f in ('F1', 'F2'))")
    log "Stage 0 gate: T1 supported = $t1; max twin yield F1/F2 = $yld (needs >= 0.5)"
    [ "$t1" = "True" ] || die "T1 not supported: Stage 1 does not start (addendum section 3: re-pilot with k = 10)"
    uv run python -c "import sys; sys.exit(0 if float(sys.argv[1]) >= 0.5 else 1)" "$yld" \
      || die "twin yield below 50% for F1 and F2 (addendum section 3)"
    log "Stage 0 gate passed"
    ;;

  stage1)
    need_server actor1
    need_addendum
    stage1_phases configs/tcav/stage1_a1_lite.yaml
    K=configs/tcav/criterion_a1_lite.yaml
    tcav preflight --config $K
    tcav relevance --config $K --workers "$WORKERS_DOCKER"
    tcav twins     --config $K --workers "$WORKERS_DOCKER"
    tcav sample    --config $K --workers "$WORKERS_SAMPLE"
    tcav report    --config $K
    ;;

  t7)
    need_server actor1
    need_addendum
    curl -sf http://127.0.0.1:8765/info >/dev/null \
      || die "GATE arm needs the feature server (uv run veritas serve --config configs/swe_bench_lite_v4.yaml; README T10)"
    t7_phases configs/tcav/stage1_a1_lite.yaml a1-lite-stage1
    ;;

  agent)
    case "${2:-}" in
      qwen3coder30b) A=configs/swe_bench_lite_v4_qwen3coder30b.yaml; T=configs/tcav/stage1_qwen3coder30b.yaml; ID=qwen3coder30b-lite-stage1 ;;
      devstral)      A=configs/swe_bench_lite_v4_devstral.yaml;      T=configs/tcav/stage1_devstral.yaml;      ID=devstral-lite-stage1 ;;
      *) die "usage: $0 agent qwen3coder30b|devstral" ;;
    esac
    need_server "$2"
    need_addendum
    [ -f data/raw/swe_bench_lite.jsonl ] || veritas fetch-data --config "$A"
    veritas prepare       --config "$A"
    veritas validate-gold --config "$A" --workers "$WORKERS_COLLECT"
    veritas screen        --config "$A"
    [ -f "$(uv run python -c "from veritas.config import load_config as l; print(l('$A').run_dir)")/split.json" ] \
      || veritas split --config "$A" --reuse-split runs/actor1-lite-v4/split.json
    tcav format-gate --config "$T" --workers "$WORKERS_COLLECT"
    passed=$(json "runs/tcav/$ID/format_gate.json" "d['passed']")
    [ "$passed" = "True" ] || die "format gate failed for $2: stop for this agent (spec section 7; report the numbers)"
    veritas collect --config "$A" --workers "$WORKERS_COLLECT"
    if [ "$2" = qwen3coder30b ]; then veritas label --config "$A" --workers "$WORKERS_COLLECT"; fi
    stage1_phases "$T"
    t7_phases "$T" "$ID"
    ;;

  rebench)
    need_server actor1
    need_addendum
    R=configs/swe_rebench_v2_v4.yaml
    T=configs/tcav/stage1_a1_rebench.yaml
    [ -f data/raw/swe_rebench_v2.jsonl ] && [ -f data/raw/exclude_swelego_ids.txt ] \
      || veritas fetch-data --config $R
    veritas prepare --config $R
    pull_images runs/actor1-rebench-v4
    veritas validate-gold --config $R --workers "$WORKERS_COLLECT"
    veritas screen        --config $R
    [ -f runs/actor1-rebench-v4/split.json ] || veritas split --config $R
    tcav format-gate --config $T --workers "$WORKERS_COLLECT"
    passed=$(json runs/tcav/a1-rebench-stage1/format_gate.json "d['passed']")
    [ "$passed" = "True" ] || die "harness check failed on SWE-rebench-V2 (see format_gate.json)"
    veritas collect --config $R --workers "$WORKERS_COLLECT"
    stage1_phases $T
    ;;

  paper)
    configs=()
    for c in configs/tcav/stage0_a1_lite.yaml configs/tcav/stage0_observed_yield.yaml \
             configs/tcav/stage1_a1_lite.yaml configs/tcav/criterion_a1_lite.yaml \
             configs/tcav/stage1_qwen3coder30b.yaml configs/tcav/stage1_devstral.yaml \
             configs/tcav/stage1_a1_rebench.yaml; do
      id=$(uv run python -c "from veritas.tcav.config import load_tcav_config as l; print(l('$c').run_dir)")
      if [ -f "$id/report.json" ]; then configs+=(--config "$c"); else log "not run (named in the paper as not run): $c"; fi
    done
    [ ${#configs[@]} -gt 0 ] || die "no finished TCAV report"
    run uv run python -m veritas.tcav.paper "${configs[@]}" --out paper_tcav/generated
    ;;

  *)
    sed -n '2,15p' "$0"; exit 2 ;;
esac
