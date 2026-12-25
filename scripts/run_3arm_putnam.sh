#!/usr/bin/env bash
# SPDX-License-Identifier: LicenseRef-MITNC-1.0
# Launch controlled 3-arm closed loop (bare vs b3e_off vs b3e_x4s) for a single-family track (default: deepseek)
# on PutnamBench with transparent dual-kernel verification on 50.56 (Lean 4.33.1 + raisin-lean --strict-axioms).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TRACK="${TRACK:-deepseek}"
RUNNER="${RUNNER:-opencode}"
MODEL="${MODEL:-opencode-go/deepseek-v4.1-flash-fast}"
BENCH_ROOT="${BENCH_ROOT:-$ROOT/.bench_sources/PutnamBench}"
SLICE_FILE="${SLICE_FILE:-$ROOT/slices/putnam_60_stratified.json}"
LIMIT="${LIMIT:-3}"
WORKERS="${WORKERS:-1}"
ANSWER_TRACK="${ANSWER_TRACK:-no_answer}"
VERIFY_HOST="${B3_VERIFY_HOST:-sansha-56}"
REMOTE_BENCH_LEAN_ROOT="${B3_REMOTE_BENCH_LEAN_ROOT:-/home/sansha-2/external/Github/PutnamBench/lean4}"
MAX_WALL="${MAX_WALL:-600}"
MAX_COST="${MAX_COST:-3.0}"
RELAY_TURNS="${RELAY_TURNS:-2}"
LANES="${LANES:-2}"
RUN_TAG="${RUN_TAG:-putnam_3arm}"

RUN_DIRS=()
for arm in bare b3e_off b3e_x4s; do
  echo "=== [b3e-math] Running track=$TRACK arm=$arm model=$MODEL limit=$LIMIT ==="
  rdir="$(python3 "$ROOT/scripts/b3e_prove.py" \
    --benchmark putnam \
    --bench-root "$BENCH_ROOT" \
    --slice-file "$SLICE_FILE" \
    --limit "$LIMIT" \
    --answer-track "$ANSWER_TRACK" \
    --track "$TRACK" \
    --arm "$arm" \
    --runner "$RUNNER" \
    --model "$MODEL" \
    --workers "$WORKERS" \
    --relay-turns "$RELAY_TURNS" \
    --lanes "$LANES" \
    --max-wall-seconds "$MAX_WALL" \
    --max-cost-usd "$MAX_COST" \
    --verify-host "$VERIFY_HOST" \
    --remote-bench-lean-root "$REMOTE_BENCH_LEAN_ROOT" \
    --run-tag "$RUN_TAG" \
    --run-model | tail -n 1)"
  echo "=== [b3e-math] Master dual-kernel acceptance: $rdir ==="
  python3 "$ROOT/scripts/b3e_prove.py" \
    --accept-run "$rdir" \
    --verify-host "$VERIFY_HOST" \
    --remote-bench-lean-root "$REMOTE_BENCH_LEAN_ROOT"
  RUN_DIRS+=("$rdir")
done

OUT_TABLE="$ROOT/runs/GRAND_TABLE_${RUN_TAG}_${TRACK}.md"
echo "=== [b3e-math] Rendering & verifying Unified Grand Table -> $OUT_TABLE ==="
python3 "$ROOT/scripts/b3e_bench_table.py" \
  --runs "${RUN_DIRS[@]}" \
  --reference-track "putnam_${ANSWER_TRACK}" \
  --out "$OUT_TABLE" \
  --verify
