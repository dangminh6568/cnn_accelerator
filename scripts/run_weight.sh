#!/usr/bin/env bash
# Chay lai toan bo verify weight_mem v4.0.  Dung: scripts/run_weight.sh [so_seed_cocotb] [so_seed_verilator]
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NC=${1:-11}; NV=${2:-25}
echo "== 1. self-test golden model =="; (cd "$ROOT/model" && python3 test_weight_model.py)
echo "== 2. cocotb (Icarus), $NC seed =="
cd "$ROOT/tb/weight_mem"
for s in $(seq 1 "$NC"); do rm -rf sim_build_$s results.xml
  SEED=$s N_RAND=30000 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
echo "== 3. Verilator + SVA, $NV seed x 100k cycle (-O0: bien dich 20 s thay vi 6 phut) =="
mkdir -p "$ROOT/build/vlw"
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_weight -Mdir "$ROOT/build/vlw" -o tb \
  "$ROOT/rtl/weight_mem.sv" "$ROOT/sva/weight_sva.sv" "$ROOT/tb/weight_mem/sv/tb_weight.sv" >/dev/null
fail=0; for s in $(seq 1 "$NV"); do "$ROOT/build/vlw/tb" +seed=$s +ncyc=100000 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator: $fail seed fail / $NV"
echo "(mutation: python3 mutation/mutate_weight.py all)"
