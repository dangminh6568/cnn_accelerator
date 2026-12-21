#!/usr/bin/env bash
# Chay lai toan bo verify post_processing v4.0.  Dung: scripts/run_post.sh [so_seed_cocotb] [so_seed_verilator]
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NC=${1:-11}; NV=${2:-50}
echo "== 1. self-test golden model =="; (cd "$ROOT/model" && python3 test_post_model.py)
echo "== 2. cocotb (Icarus), $NC seed =="
cd "$ROOT/tb/post_processing"
for s in $(seq 1 "$NC"); do rm -rf sim_build_$s results.xml
  SEED=$s N_RAND=30000 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
echo "== 3. Verilator + SVA, $NV seed x 200k cycle =="
mkdir -p "$ROOT/build/vl_base"
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style --top-module tb_post -Mdir "$ROOT/build/vl_base" -o tb \
  "$ROOT/rtl/post_processing.sv" "$ROOT/sva/post_sva.sv" "$ROOT/tb/post_processing/sv/tb_post.sv" >/dev/null
fail=0; for s in $(seq 1 "$NV"); do "$ROOT/build/vl_base/tb" +seed=$s +ncyc=200000 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator: $fail seed fail / $NV"
echo "(mutation: python3 mutation/mutate.py all)"
