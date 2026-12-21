#!/bin/bash
# usage: run_verilator_pea.sh <pe_array.sv> <builddir> [coverage]   (dung rtl/pe.sv goc, hoac PE_RTL=... de doi)
PEA=$(realpath "$1"); B=$2; COV=${3:-}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PE=$(realpath "${PE_RTL:-$ROOT/rtl/pe.sv}")
rm -rf "$B"; mkdir -p "$B"; B=$(realpath "$B")
FLAGS="--cc --exe --build --timing --assert -Wno-fatal -Wno-lint --top-module tb_pe_array -Mdir $B"
[ -n "$COV" ] && FLAGS="$FLAGS --coverage"
verilator $FLAGS "$PE" "$PEA" "$ROOT/tb/pe_array/pe_array_wrap.sv" "$ROOT/sva/pe_array_sva.sv" \
    "$ROOT/tb/pe_array/tb_pe_array.sv" "$ROOT/scripts/sim_main_pea.cpp" > "$B/build.log" 2>&1 \
    || { echo "BUILD FAIL"; tail -20 "$B/build.log"; exit 2; }
( cd "$B" && ./Vtb_pe_array +SEED=${SEED:-1} > run.log 2>&1 )
grep -E "TB_PEA|%Error|violated|ERR" "$B/run.log" | head -8
