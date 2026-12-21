#!/bin/bash
# usage: regress_pe.sh [seeds...]  -- chay cocotb(Icarus) + Verilator SV cho RTL goc, nhieu seed
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SEEDS=${@:-1 2 3 4 5}
rc=0
for s in $SEEDS; do
  out=$(cd "$ROOT/tb/pe" && SEED=$s make 2>&1 | grep -E "TESTS=")
  p=$(echo "$out" | grep -o "PASS=[0-9]*" | cut -d= -f2); f=$(echo "$out" | grep -o "FAIL=[0-9]*" | cut -d= -f2)
  v=$(SEED=$s "$ROOT/scripts/run_verilator.sh" "$ROOT/rtl/pe.sv" "$ROOT/build/vl_seed$s" | grep RESULT)
  echo "seed=$s  cocotb PASS=$p FAIL=$f | verilator: $v"
  [ "$f" != "0" ] && rc=1; echo "$v" | grep -q PASS || rc=1
done
exit $rc
