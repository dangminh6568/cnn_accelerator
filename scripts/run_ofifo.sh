#!/usr/bin/env bash
# Chay lai toan bo verify output_fifo v4.0.  Dung: scripts/run_ofifo.sh [so_seed_cocotb] [so_seed_verilator]
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NC=${1:-11}; NV=${2:-25}
echo "== 1. self-test golden model =="; (cd "$ROOT/model" && python3 test_fifo_model.py)
echo "== 2. cocotb (Icarus), $NC seed =="
cd "$ROOT/tb/output_fifo"
for s in $(seq 1 "$NC"); do rm -rf sim_build_$s results.xml
  SEED=$s N_RAND=30000 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'; done
echo "== 2b. cocotb chi nhin cong (PORT_ONLY), seed 1 =="
rm -rf sim_build_p results.xml; SIM_BUILD=sim_build_p PORT_ONLY=1 SEED=1 make 2>&1 | grep -E "TESTS=|FAIL " | sed 's/ \+/ /g'
echo "== 3. Verilator + SVA, $NV seed x 100k cycle =="
mkdir -p "$ROOT/build/vlo"
# Verilator 5.020 (nhu Icarus 12) khong nhan 'fifo_mem <= '0' tren mang: ban sao CHI cho mo phong, RTL goc khong sua
sed -E "s/fifo_mem <= '0;/for (int zi = 0; zi < OFIFO_DEPTH; zi++) fifo_mem[zi] <= '0;/" "$ROOT/rtl/output_fifo.sv" > "$ROOT/build/vlo/output_fifo_vl.sv"
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_ofifo -Mdir "$ROOT/build/vlo" -o tb \
  "$ROOT/build/vlo/output_fifo_vl.sv" "$ROOT/sva/ofifo_sva.sv" "$ROOT/tb/output_fifo/sv/tb_ofifo.sv" >/dev/null
fail=0; for s in $(seq 1 "$NV"); do "$ROOT/build/vlo/tb" +seed=$s +ncyc=100000 2>&1 | grep -q TB_DONE || { echo "seed $s FAIL"; fail=$((fail+1)); }; done
echo "Verilator: $fail seed fail / $NV"
echo "== 4. Tich hop control_fsm + output_fifo (OI-07), DLY=4 theo spec =="
verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 -GDLY=4 --top-module tb_sys -Mdir "$ROOT/build/vlo_sys" -o tb \
  "$ROOT/build/vlo/output_fifo_vl.sv" "$ROOT/rtl/control_fsm.sv" "$ROOT/tb/output_fifo/sv/tb_sys.sv" >/dev/null
fail=0; for s in $(seq 1 "$NV"); do "$ROOT/build/vlo_sys/tb" +seed=$s +nlayers=300 2>&1 | grep -q SYS_DONE || { echo "sys seed $s FAIL"; fail=$((fail+1)); }; done
echo "System: $fail seed fail / $NV   (do do nhay: verilator ... -GDLY=5 => ky vong TRAN FIFO)"
echo "(mutation: python3 mutation/mutate_ofifo.py all all   # 70 mutant, 4 che do)"
