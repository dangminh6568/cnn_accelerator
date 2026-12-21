#!/usr/bin/env bash
# Chay lai bench control_fsm v4.0 tren BAN SUA OI-02 (rtl_fix/control_fsm_fixed.sv). Mo hinh/SVA o che do FIXED (FSM_FIX=1, +fixed).
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; NC=${1:-11}; NV=${2:-25}
echo "== 1. self-test model (FIXED) =="; (cd "$ROOT/model" && FSM_FIX=1 python3 test_fsm_model.py) || exit 1
cd "$ROOT/tb/control_fsm"
echo "== 2. cocotb, $NC seed =="
for s in $(seq 1 "$NC"); do rm -rf sim_build_fx$s results.xml
  FSM_FIX=1 SIM_BUILD=sim_build_fx$s RTL="$ROOT/rtl_fix/control_fsm_fixed.sv" SEED=$s N_RAND=30000 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
rm -rf sim_build_fx* results.xml __pycache__
echo "== 3. Verilator + SVA (+fixed), $NV seed =="
cd "$ROOT"; mkdir -p build/vlf_fix
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_fsm -Mdir build/vlf_fix -o tb \
  rtl_fix/control_fsm_fixed.sv sva/fsm_sva.sv tb/control_fsm/sv/tb_fsm.sv >/dev/null 2>&1
f=0; for s in $(seq 1 "$NV"); do build/vlf_fix/tb +seed=$s +ncyc=100000 +fixed 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; f=$((f+1)); }; done
echo "Verilator: $f seed fail / $NV"
