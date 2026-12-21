#!/usr/bin/env bash
# Chay lai toan bo verify skip_mem v4.0.  Dung: scripts/run_skip.sh [so_seed_cocotb] [so_seed_verilator]
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NC=${1:-11}; NV=${2:-25}
echo "== 1. self-test golden model =="; (cd "$ROOT/model" && python3 test_skip_model.py)
echo "== 2. cocotb (Icarus), $NC seed =="
cd "$ROOT/tb/skip_mem"
for s in $(seq 1 "$NC"); do rm -rf sim_build_$s results.xml
  SEED=$s N_RAND=30000 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
echo "== 3. Verilator + SVA, $NV seed x 100k cycle =="
mkdir -p "$ROOT/build/vls"
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_skip -Mdir "$ROOT/build/vls" -o tb \
  "$ROOT/rtl/skip_mem.sv" "$ROOT/sva/skip_sva.sv" "$ROOT/tb/skip_mem/sv/tb_skip.sv" >/dev/null
fail=0; for s in $(seq 1 "$NV"); do "$ROOT/build/vls/tb" +seed=$s +ncyc=100000 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator: $fail seed fail / $NV"
echo "(mutation: python3 mutation/mutate_skip.py all)"
