#!/usr/bin/env bash
# Chay lai toan bo verify line_buffer v4.0.  Dung: scripts/run_lbuf.sh [so_seed_cocotb] [so_seed_verilator]
# RTL goc (rtl/line_buffer.sv + rtl/control_fsm.sv): K = 3, 5 phai PASS; K = 1 phai FAIL (OI-02 / BUG-LBUF-01, ky vong).
# He thong DA SUA (rtl_fix/control_fsm_fixed.sv: them 1 cycle cho phep sau khi oy doi): K = 1, 3, 5 deu phai PASS.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NC=${1:-11}; NV=${2:-25}
echo "== 1. self-test golden model =="; (cd "$ROOT/model" && python3 test_lbuf_model.py) || exit 1
cd "$ROOT/tb/line_buffer"
echo "== 2. cocotb, RTL GOC, K = 3,5 (K1=0), $NC seed: ky vong 9/10 PASS, chi lbuf09 (K = 1, OI-02) FAIL =="
for s in $(seq 1 "$NC"); do rm -rf sim_build_$s results.xml
  SEED=$s N_RAND=40 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
echo "== 3. cocotb, FSM DA SUA (FIX=1 K1=1), $NC seed: ky vong 10/10 PASS =="
for s in $(seq 1 "$NC"); do rm -rf sim_build_f$s results.xml
  SIM_BUILD=sim_build_f$s FIX=1 K1=1 FSMRTL="$ROOT/rtl_fix/control_fsm_fixed.sv" SEED=$s N_RAND=40 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
rm -rf sim_build_* results.xml __pycache__
cd "$ROOT"
VF="-Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --binary --assert --timing --top-module tb_lbuf"
mkdir -p build/vlbuf build/vlbuf_fix
echo "== 4. Verilator + SVA, RTL GOC, $NV seed: K = 3,5 phai PASS =="
verilator $VF -Mdir build/vlbuf -o tb rtl/control_fsm.sv rtl/line_buffer.sv tb/line_buffer/sv/tb_lbuf.sv >/dev/null 2>&1
fail=0; for s in $(seq 1 "$NV"); do build/vlbuf/tb +seed=$s +nframes=300 +k1=0 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator (K = 3,5): $fail seed fail / $NV"
echo "-- K = 1 (OI-02), ky vong FAIL:"; build/vlbuf/tb +seed=1 +nframes=100 +k1only=1 2>&1 | grep -E "IDEAL|TB_" | head -2
echo "== 5. Verilator + SVA, FSM DA SUA, K = 1,3,5, $NV seed: ky vong PASS =="
verilator $VF -Mdir build/vlbuf_fix -o tb rtl_fix/control_fsm_fixed.sv rtl/line_buffer.sv tb/line_buffer/sv/tb_lbuf.sv >/dev/null 2>&1
fail=0; for s in $(seq 1 "$NV"); do build/vlbuf_fix/tb +seed=$s +nframes=300 +k1=1 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator (da sua): $fail seed fail / $NV"
echo "(mutation: JOBS=2 python3 mutation/mutate_lbuf.py all all   # 64 mutant; coverage: scripts/covsum.py)"
