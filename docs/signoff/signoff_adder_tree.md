# Sign-off report for module `adder_tree`

| Item | Content |
| --- | --- |
| Module | `adder_tree` (`rtl/adder_tree.sv`), original RTL, **not modified** |
| Spec | CONVX v3.0/v4.0 Section 6.7 (v4.0: unchanged); Sections 4.1, 4.3 (bit widths) |
| Test plan | `docs/vplan_adder_tree.md` (v0.2) |
| Date | 2026-11-28 |
| Tools | Icarus Verilog + cocotb (4-state); Verilator 5.020 (SVA, coverage); Python |
| **Conclusion** | **Passed.** No RTL bug found. Every test passes with 5 seeds in both environments, functional coverage 100%, code coverage 100%, mutation 13/13. Two points need the spec owner to decide (Q-TREE-01, 02), and there are the limitations in Section 6. |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS: the 3-stage pipeline matches the direct statement of REQ-TREE-01/02 (200 random valid sequences) and numpy; the extreme 8×16384 = 131 072 matches spec Section 4.1 |
| cocotb (Icarus), 9 tests, seeds 1..5 | 5/5 seeds PASS (9/9 tests, ALL_COV=1) |
| SV bench + SVA (Verilator), seeds 1..5 | 5/5 seeds PASS, 0 scoreboard errors, 0 assertions fired (seed 1: 103 678 cycles) |
| Self-counted toggle (SV bench) | 1024/1024 bits of `pe_in` and 160/160 bits of `tree_out` all went up and down |

## 2. Cross-check against the test plan

| ID | Test performed | Result |
| --- | --- | --- |
| TREE-01 | `tree01_fingerprint` | Pass |
| TREE-02 | `tree02_isolation` (64 one-hot lanes, each row with its own bit) | Pass |
| TREE-03 | `tree03_extremes` (extremes for each bit width of stages 1, 2, 3; the whole INT16 range) | Pass |
| TREE-04 | `tree04_random_stream` (30 000 cycles of continuous valid) | Pass |
| TREE-05, 06 | `tree05_06_valid_patterns` (single pulses, gaps 1..9, runs, junk when `valid=0`; the full state of every stage compared each cycle) | Pass |
| TREE-07 | `tree07_reset` (24 combinations of transactions before reset × gap; all 8 states `(v1,v2,vout)`) | Pass |
| TREE-08 | `tree08_x` (Icarus): X on `pe_in` when `valid=0`; reset while `pe_in` is X | Pass |
| TREE-09 | Check 1 ns after changing the inputs, in `cycle()` and `cyc()` | Pass |
| TREE-10 | `tree10_random_with_reset` (40 000 cycles) | Pass |

## 3. Assertions (`sva/adder_tree_sva.sv`)

| ID | Result |
| --- | --- |
| SVA-T1 (valid = `pe_valid_in` delayed by 3, both directions) | No violation |
| SVA-T2 (column sum correct, 8 columns) | No violation |
| SVA-T3 (`tree_out` changes only when valid) | No violation |
| SVA-T4 (`stg1`, `stg2` change only when valid) | No violation |
| SVA-T5 (async reset clears immediately) | No violation |
| SVA-T6 (no X/Z) | **cocotb/Icarus only** (checked in `check()`); not written as an SV property |

## 4. Coverage

**Functional (cocotb, all 5 seeds 100%):** COV-T1 64/64; COV-T2 56/56; COV-T3 4/4 (stages 1 and 2 reach the highest bit in both signs); COV-T4 4/4 and 4/4; COV-T5 8/8; COV-T6 touched.

**Code `rtl/adder_tree.sv` (Verilator, seed 1):** line 7/7, branch 8/8, toggle 166/166, 0 points untouched. This module has no repeated instances so the figures are more meaningful for `pe_array`; even so, Verilator still creates no toggle for wide arrays at the ports, so the separate toggle counter of Section 1 is kept.

## 5. Mutation

"Caught" condition: a test fails or an SVA fires; compile errors do not count.

| # | Deliberate defect | cocotb | Verilator | Result |
| --- | --- | --- | --- | --- |
| MT1 | `stg1[1]` duplicates row 2 | 9 tests fail | SVA-T2 | Caught |
| MT2 | Drop row 7 | 9 tests fail | SVA-T2 | Caught |
| MT3 | Column mix-up (column 3 takes column 2) | 9 tests fail | SVA-T2 | Caught |
| MT4 | `stg1_sum` narrowed to 16 bits | TREE-03 onward | SVA-T2 | Caught |
| MT5 | `stg2_sum` narrowed to 17 bits | TREE-03 onward | SVA-T2 | Caught |
| MT6 | Final addition truncated to 18 bits | TREE-03 onward | SVA-T2 | Caught |
| MT7 | `valid_stg2 <= pe_valid_in` | 9 tests fail | SVA-T4 | Caught |
| MT8 | Stage 1 updates unconditionally | 9 tests fail | SVA-T4 | Caught (see note 1) |
| MT9 | Synchronous reset | TREE-07, 08, 10 | SVA-T5 | Caught |
| MT10 | Reset does not clear `tree_out` | TREE-01 | SVA-T5 | Caught |
| MT11 | Stage 3 enabled by `valid_stg1` | 9 tests fail | SVA-T2 | Caught |
| MT12 | `stg2[1]` duplicates a branch | 9 tests fail | SVA-T2 | Caught |
| MT13 | Stage 2 enabled by `valid_stg2` | 9 tests fail | SVA-T4 | Caught |
| MT14 | Row permutation within a pair | 9 tests fail | 203 729 ERR lines | Caught thanks to the internal-stage check (see note 2) |

**Mutation score: 13/13 (non-equivalent).**

**Note 1 (MT8).** This defect **changes nothing at the output port** because stage 2 reads `stg1_sum` only when `valid_stg1 = 1`. It shows only by looking inside the internal stage (REQ-TREE-03 says "the data of **each stage** holds its value"). When I reran cocotb with `PORT_ONLY=1`, the only failure left was the X check on `stg1` in TREE-08, which is still looking at an internal stage.

**Note 2 (MT14), my prediction was half wrong.** Addition is commutative, so swapping rows within a pair is **not observable at the output port**: the test plan predicted "survives, equivalent". In practice it is caught because the bench also compares the `stg1_sum` values with the model using exactly the pairs `0+1, 2+3, 4+5, 6+7` stated in spec Section 6.7. Checking with `PORT_ONLY=1`: MT14 survives 9/9 tests, confirming it is equivalent at the port. So the correct classification is **equivalent at the port, but not equivalent according to the spec's structure**; whether it is caught depends on Q-TREE-02.

## 6. Limitations (stated plainly)

1. **The bench is stricter than the port contract.** The per-stage internal value check relies on a wrapper with hierarchical references `dut.stg1_sum`, `dut.stg2_sum`, `dut.valid_stg1`, `dut.valid_stg2`. Renaming these signals in the RTL breaks the wrapper (a compile error, not silent).
2. Mutation is 14 hand-written defects, not an automatic tool.
3. Verilator is 2-state: X/Z checks (TREE-08, SVA-T6) run only on Icarus.
4. Formal has not been run. An 8-operand adder tree cannot be exhausted by simulation (2^1024 combinations); formal (for example SymbiYosys proving `tree_out` = column sum) would be stronger exactly here. This is the work I recommend doing next.
5. Only `CIN_TILE = 8` is verified (hand-written RTL, OI-09).
6. `pe_in` values outside the PE range (the full INT16) are tried as a robustness check, not a spec requirement.
7. Reset is released only on the falling clk edge (REQ-SYS-04); releasing right at the rising edge is not tried.

## 7. Open questions

| ID | Content | Status |
| --- | --- | --- |
| Q-TREE-01 | The spec does not say the stage data return to 0 after reset; the RTL returns to 0. The testbench treats a mismatch in the "no transaction since reset" state as a soft check (currently 0 mismatches). | Open, spec question |
| Q-TREE-02 | Are the values of the internal stages (`stg1_sum`, `stg2_sum`) part of the contract? Spec Section 6.7 describes the addition pairs and the 17/18-bit widths, so the bench checks them; if only the output port is the contract, MT8 and MT14 become equivalent mutants. | Open, the spec owner needs to decide |
| Q-TREE-03 | The 17/18-bit widths of stages 1/2 are the **minimum** for the PE range (a pair of +16384 + 16384 = 32768 needs 17 bits; the upper half 65 536 needs 18 bits), with no spare. MT4 and MT5 prove this. If `RESULT_WIDTH` increases, the stage widths follow the parameter, while the 20 bits of `tree_out` stay fixed by `ADDER_WIDTH`. | Noted, not a bug |

## 8. Lessons

- **An "equivalent" mutant needs to be verified, not just predicted.** I predicted that MT14 would survive; the bench caught it, so I additionally measured with the port-only mode to know exactly where the defect sits instead of trusting the prediction.
- **The observation point decides what can be checked.** MT8 and MT14 are invisible at the port; only looking at the internal stage reveals them. The question "what is the contract" (Q-TREE-02) is worth more than trying to catch more mutants.
- **Bit width is a silent defect.** Truncating 1 bit in stage 2 (MT5) shows only at a few extreme values; values must be built per stage (exactly 32768, 65536, 131072) instead of waiting for randomness.
- **Commutativity blinds ordering.** At the output port, the correctness of the addition order within a column cannot be checked, only missing rows, duplicated rows and column mix-ups.

## 9. Completion criteria (vplan Section 8)

- [x] Every P0, P1 passes 5 seeds in both environments.
- [x] Functional coverage COV-T1..T6 100%; toggle complete; code coverage 100%.
- [x] Mutation: 13/13 non-equivalent caught; MT14 clearly classified in Section 5.
- [x] No open bugs; Q-TREE-01, 02 are spec questions.

## 10. How to rerun

```bash
cd tb/adder_tree && SEED=1 make                 # cocotb + Icarus
PORT_ONLY=1 SEED=1 make                         # look only at the output port (measure the blind spot)
scripts/run_verilator_tree.sh rtl/adder_tree.sv build/vl_tree cov
python3 scripts/cov_report.py build/vl_tree/coverage.dat rtl/adder_tree.sv
scripts/regress_tree.sh 1 2 3 4 5
python3 scripts/mutation_adder_tree.py
```
