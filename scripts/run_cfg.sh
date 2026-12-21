#!/usr/bin/env bash
# Chay lai toan bo verify cfg_reg_block v4.0.  Dung: scripts/run_cfg.sh [so_seed_cocotb] [so_seed_verilator]
# Moi seed cocotb mat ~20 s.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NC=${1:-11}; NV=${2:-25}
echo "== 1. self-test golden model =="; (cd "$ROOT/model" && python3 test_cfg_model.py)
echo "== 2. cocotb (Icarus), $NC seed =="
cd "$ROOT/tb/cfg_reg_block"
for s in $(seq 1 "$NC"); do rm -rf sim_build_$s results.xml
  SEED=$s N_RAND=30000 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
echo "== 2b. cocotb chi nhin cong (PORT_ONLY), seed 1 =="
rm -rf sim_build_1 results.xml; PORT_ONLY=1 SEED=1 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'
echo "== 3. Verilator + SVA, $NV seed x 100k cycle =="
mkdir -p "$ROOT/build/vlc"
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_cfg -Mdir "$ROOT/build/vlc" -o tb \
  "$ROOT/rtl/cfg_reg_block.sv" "$ROOT/sva/cfg_sva.sv" "$ROOT/tb/cfg_reg_block/sv/tb_cfg.sv" >/dev/null
fail=0; for s in $(seq 1 "$NV"); do "$ROOT/build/vlc/tb" +seed=$s +ncyc=100000 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator: $fail seed fail / $NV"
echo "(mutation: python3 mutation/mutate_cfg.py all   # 151 mutant, 3 che do)"
