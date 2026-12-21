#!/bin/bash
# usage: regress_acc.sh [seeds...]  -- cocotb(Icarus) + Verilator SV cho accumulator_bank goc, nhieu seed
# (moi seed: hai moi truong chay song song)
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SEEDS=${@:-1 2 3 4 5}
rc=0
for s in $SEEDS; do
  ( cd "$ROOT/tb/accumulator_bank" && SEED=$s COV_OUT="$ROOT/build/cov_acc_seed$s.txt" make > "$ROOT/build/acc_cocotb_seed$s.log" 2>&1 ) &
  ( SEED=$s "$ROOT/scripts/run_verilator_acc.sh" "${ACC_RTL:-$ROOT/rtl/accumulator_bank.sv}" "$ROOT/build/vlacc_seed$s" > "$ROOT/build/acc_vl_seed$s.log" 2>&1 ) &
  wait
  out=$(grep -E "TESTS=" "$ROOT/build/acc_cocotb_seed$s.log")
  p=$(echo "$out" | grep -o "PASS=[0-9]*" | cut -d= -f2); f=$(echo "$out" | grep -o "FAIL=[0-9]*" | cut -d= -f2)
  v=$(grep RESULT "$ROOT/build/acc_vl_seed$s.log")
  cov=$(grep -o "ALL_COV=[01]" "$ROOT/build/cov_acc_seed$s.txt" 2>/dev/null)
  echo "seed=$s  cocotb PASS=$p FAIL=$f $cov | verilator: $v"
  [ "$f" != "0" ] && rc=1; echo "$v" | grep -q PASS || rc=1
done
exit $rc
