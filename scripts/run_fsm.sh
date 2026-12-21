#!/usr/bin/env bash
# Chay lai toan bo verify control_fsm v4.0.  Dung: scripts/run_fsm.sh [so_seed_cocotb] [so_seed_verilator]
# Moi seed cocotb mat ~75 s (13 test, co ResNet-8 206 848 tap).
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NC=${1:-11}; NV=${2:-25}
echo "== 1. self-test golden model =="; (cd "$ROOT/model" && python3 test_fsm_model.py)
echo "== 2. cocotb (Icarus), $NC seed =="
cd "$ROOT/tb/control_fsm"
for s in $(seq 1 "$NC"); do rm -rf sim_build_$s results.xml
  SEED=$s N_RAND=30000 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
echo "== 2b. cocotb chi nhin cong (PORT_ONLY), seed 1 =="
rm -rf sim_build results.xml; PORT_ONLY=1 SEED=1 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'
echo "== 3. Verilator + SVA, $NV seed x 100k cycle =="
mkdir -p "$ROOT/build/vlf"
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_fsm -Mdir "$ROOT/build/vlf" -o tb \
  "$ROOT/rtl/control_fsm.sv" "$ROOT/sva/fsm_sva.sv" "$ROOT/tb/control_fsm/sv/tb_fsm.sv" >/dev/null
fail=0; for s in $(seq 1 "$NV"); do "$ROOT/build/vlf/tb" +seed=$s +ncyc=100000 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator: $fail seed fail / $NV"
echo "(mutation: python3 mutation/mutate_fsm.py all   # 87 mutant, 3 che do)"
