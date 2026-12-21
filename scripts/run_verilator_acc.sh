#!/bin/bash
# usage: run_verilator_acc.sh <accumulator_bank.sv> <builddir> [coverage]
ACC=$(realpath "$1"); B=$2; COV=${3:-}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
rm -rf "$B"; mkdir -p "$B"; B=$(realpath "$B")
FLAGS="--cc --exe --build --timing --assert -Wno-fatal -Wno-lint --top-module tb_accumulator_bank -Mdir $B"
[ -n "$COV" ] && FLAGS="$FLAGS --coverage"
verilator $FLAGS "$ACC" "$ROOT/tb/accumulator_bank/accumulator_bank_wrap.sv" "$ROOT/sva/accumulator_bank_sva.sv" \
    "$ROOT/tb/accumulator_bank/tb_accumulator_bank.sv" "$ROOT/scripts/sim_main_acc.cpp" > "$B/build.log" 2>&1 \
    || { echo "BUILD FAIL"; tail -20 "$B/build.log"; exit 2; }
( cd "$B" && ./Vtb_accumulator_bank +SEED=${SEED:-1} > run.log 2>&1 )
grep -E "TB_ACC|%Error|violated|ERR" "$B/run.log" | head -8
