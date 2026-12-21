#!/bin/bash
# usage: run_verilator.sh <rtl.sv> <builddir> [coverage]
RTL=$(realpath "$1"); B=$2; COV=${3:-}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
rm -rf "$B"; mkdir -p "$B"; B=$(realpath "$B")
FLAGS="--cc --exe --build --timing --assert -Wno-fatal -Wno-lint --top-module tb_pe -Mdir $B"
[ -n "$COV" ] && FLAGS="$FLAGS --coverage"
verilator $FLAGS "$RTL" "$ROOT/sva/pe_sva.sv" "$ROOT/tb/pe/tb_pe.sv" "$ROOT/scripts/sim_main.cpp" > "$B/build.log" 2>&1 || { echo "BUILD FAIL"; tail -20 "$B/build.log"; exit 2; }
( cd "$B" && ./Vtb_pe +SEED=${SEED:-1} > run.log 2>&1 )
grep -E "TB_PE|%Error|violated|ERR" "$B/run.log" | head -8
