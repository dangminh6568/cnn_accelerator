#!/bin/bash
# usage: run_verilator_tree.sh <adder_tree.sv> <builddir> [coverage]
TREE=$(realpath "$1"); B=$2; COV=${3:-}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
rm -rf "$B"; mkdir -p "$B"; B=$(realpath "$B")
FLAGS="--cc --exe --build --timing --assert -Wno-fatal -Wno-lint --top-module tb_adder_tree -Mdir $B"
[ -n "$COV" ] && FLAGS="$FLAGS --coverage"
verilator $FLAGS "$TREE" "$ROOT/tb/adder_tree/adder_tree_wrap.sv" "$ROOT/sva/adder_tree_sva.sv" \
    "$ROOT/tb/adder_tree/tb_adder_tree.sv" "$ROOT/scripts/sim_main_tree.cpp" > "$B/build.log" 2>&1 \
    || { echo "BUILD FAIL"; tail -20 "$B/build.log"; exit 2; }
( cd "$B" && ./Vtb_adder_tree +SEED=${SEED:-1} > run.log 2>&1 )
grep -E "TB_TREE|%Error|violated|ERR" "$B/run.log" | head -8
