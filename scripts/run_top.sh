#!/bin/bash
# Chay lai toan bo verify conv_accel_top v4.0.  Dung: scripts/run_top.sh [so_seed=5]. Can scripts/env_vl548.sh (Verilator >= 5.036 cho cocotb).
ROOT=$(cd "$(dirname "$0")/.." && pwd); source "$ROOT/scripts/env_vl548.sh"; NS=${1:-5}
echo "== 1. self-test golden model =="; (cd $ROOT/model && python3 test_top_model.py)
cd $ROOT/tb/top
for fix in 1 0; do
  echo "== 2. cocotb + Verilator, FIX=$fix (control_fsm $([ $fix = 1 ] && echo da sua OI-02 || echo goc)), $NS seed =="
  for s in $(seq 1 $NS); do
    FIX=$fix SEED=$s N_LAYERS=60 make 2>&1 | grep -E "TESTS=|K=1:|FAIL " | sed 's/ \+/ /g'
  done
done
echo "== 3. ResNet-8 du 9 run =="
for fix in 1 0; do RESNET=1 FIX=$fix SEED=1 make 2>&1 | grep -E "TESTS=|run [0-9]:|ResNet" | sed 's/ \+/ /g'; done
echo "(mutation: python3 mutation/mutate_top.py   # 71 mutant)"
