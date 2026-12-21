#!/usr/bin/env bash
# Chay lai toan bo verify bias_mem v4.0.  Dung: scripts/run_bias.sh [so_seed_cocotb] [so_seed_verilator]
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NC=${1:-11}; NV=${2:-50}
echo "== 1. self-test golden model =="; (cd "$ROOT/model" && python3 test_bias_model.py)
echo "== 2. cocotb (Icarus), $NC seed =="
cd "$ROOT/tb/bias_mem"
for s in $(seq 1 "$NC"); do rm -rf sim_build_$s results.xml
  SEED=$s N_RAND=30000 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
echo "== 3. Verilator + SVA, $NV seed x 200k cycle =="
mkdir -p "$ROOT/build/vlb"
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style --top-module tb_bias -Mdir "$ROOT/build/vlb" -o tb \
  "$ROOT/rtl/bias_mem.sv" "$ROOT/sva/bias_sva.sv" "$ROOT/tb/bias_mem/sv/tb_bias.sv" >/dev/null
fail=0; for s in $(seq 1 "$NV"); do "$ROOT/build/vlb/tb" +seed=$s +ncyc=200000 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator: $fail seed fail / $NV"
echo "(mutation: python3 mutation/mutate_bias.py all)"
