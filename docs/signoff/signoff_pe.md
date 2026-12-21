# Sign-off report for module `pe`

| Item | Content |
| --- | --- |
| Module | `pe` (`rtl/pe.sv`), original RTL, **not modified** |
| Spec | CONVX v3.0 Section 6.5; v4.0 states `pe` is unchanged, so the results apply to both |
| Test plan | `docs/vplan_pe.md` |
| Date | 2026-11-26 |
| Tools | Icarus Verilog 12.0 + cocotb 2.1.0 (4-state); Verilator 5.020 (2-state, SVA, code coverage); Python 3.13 |
| **Conclusion** | **Passed.** No bug found. The P0/P1/P2 items have run and passed, coverage is met, mutation 8/8. A few limitations are listed in Section 6. |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS: 65 536 pairs against numpy; the extremes (−128)×(−128)=16384 and (−128)×127=−16256 match spec Section 4.1 |
| cocotb (Icarus), 7 tests, seeds 1..5 | 5/5 seeds PASS (7/7 tests per seed) |
| SV bench + SVA (Verilator), seeds 1..5 | 5/5 seeds PASS, 0 scoreboard errors, 0 assertions fired, 0 violations of soft check SVA-04 |
| Exhaustive PE-02 | 65 536/65 536 pairs correct, valid on every consecutive cycle |
| Cycles per seed | about 177 000 (cocotb), 193 840 (SV bench) |

## 2. Cross-check against the test plan

| ID | Test performed | Result |
| --- | --- | --- |
| PE-01 | `pe01_single` + SV bench | Pass |
| PE-02 | `pe02_exhaustive` (exhaustive + named extremes) | Pass |
| PE-03, 04, 05 | `pe03_pe04_pe05_random_valid`: run 1..16, gap 1..16, single pulses, junk when `valid_in=0` | Pass |
| PE-06, 07 | `pe06_pe07_reset`: 8 COV-06 combinations, reset dropped mid-cycle, `valid_in=1` held during reset | Pass |
| PE-08 | `pe08_random_with_reset`: 60 000 cycles, random 1..3-cycle resets | Pass |
| PE-09 | `pe09_x_propagation` (Icarus): X on `weight_in`/`act_in` when `valid_in=0`, reset while the inputs are X | Pass |

## 3. Assertions

| ID | Result | Where checked |
| --- | --- | --- |
| SVA-01 (correct, signed multiplication) | No violation | `sva/pe_sva.sv`, Verilator |
| SVA-02 (1-cycle latency) | No violation | idem |
| SVA-03 (no ghost valid) | No violation | idem |
| SVA-04 (hold the value, **soft check**) | No violation | idem + cocotb scoreboard |
| SVA-05 (async reset clears immediately) | No violation | SVA in Verilator; 1 ns after the falling edge in cocotb |
| SVA-06 (no X/Z) | No violation | **cocotb/Icarus only** (Verilator has no X) |

## 4. Coverage

**Functional (computed in cocotb, all 5 seeds reach 100%)**

| ID | Reached |
| --- | --- |
| COV-01 weight / act value classes | 7/7 and 7/7 |
| COV-02 weight × act cross | 49/49 |
| COV-03 result classes | 5/5 |
| COV-04 run length | 4/4 |
| COV-05 gap length | 4/4 |
| COV-06 state at reset | 8/8 |
| COV-07 first transaction after reset | touched (300 times) |

**Code coverage `rtl/pe.sv` (Verilator)**

| Type | Reached |
| --- | --- |
| Toggle | 52/52 (including all 16 bits of `data_out`) |
| Branch | 4/4 (including the reset branch, touched 1748 times) |
| Line | 1/1 (Verilator merges this file into a single block) |
| Points not touched | 0 |

## 5. Mutation

Eight deliberate defects per vplan Section 9, run in both environments. A mutant counts as "caught" only when a specific test fails or an SVA fires (compile errors do not count).

| # | Deliberate defect | Caught by cocotb | Caught by Verilator | Result |
| --- | --- | --- | --- | --- |
| M1 | Remove `signed` on `act_in` | PE-01, 02, 03, 06/07, 08, 09 | SVA-01 | Caught |
| M2 | Remove `if (valid_in)` around `result` | PE-09 (X propagating into `data_out`), soft check | SVA-04 | Caught (see note) |
| M3 | Delay `valid_out` by 1 more cycle | PE-01, 02, 03, 06/07, 08, 09 | SVA-02 | Caught |
| M4 | Combinational `valid_out` (latency 0) | PE-01, 02, 03, 06/07, 08, 09 | SVA-03 | Caught |
| M5 | Reset does not clear `result` | PE-01, 06/07, 08, 09 | SVA-05 | Caught |
| M6 | Synchronous reset | PE-06/07, 08, 09 | SVA-05 | Caught |
| M7 | Result truncated to 15 bits | PE-02, 03, 09 | SVA-01 | Caught |
| M8 | Invert the sign when both operands are negative | PE-01, 02, 03, 08, 09 | SVA-01 | Caught |

**Mutation score: 8/8.**

**Note on M2.** This defect shows only thanks to the "hold" check (soft) and to X propagation. Because the spec says `data_out` is meaningful only when `valid_out = 1` and `adder_tree` latches only when valid, M2 **does not change the observable behavior at system level** (almost an equivalent mutant). That means that if you later decide "hold" is not a requirement, M2 will legitimately survive. See Q-PE-01.

## 6. Limitations (stated plainly)

1. **Functional coverage is hand-written in Python**, not a simulator covergroup. It is enough to show that the situations were touched, but there is no standard merge/report tool.
2. **Verilator is 2-state.** All X/Z checks (SVA-06, PE-09) run only on Icarus through cocotb; SVA-06 is not written as an SV property.
3. **Line coverage has only 1 point** because of how Verilator merges, so the "100%" figure here carries almost no information; branch and toggle are the meaningful parts.
4. **Mutation is 8 hand-written defects**, not an automatic mutation tool; it has not been shown that no other defect slips through.
5. **Formal has not been run** (SymbiYosys) for `pe`. For this module, exhaustively testing 65 536 pairs has replaced almost all the value of formal on the arithmetic side.
6. **Reset release** in the testbench is half a cycle before the rising edge (the clk falling edge), which satisfies REQ-SYS-04 but does not try releasing right at the rising edge (a setup/recovery violation, outside what functional simulation of the RTL covers).

## 7. Open questions

| ID | Content | Status |
| --- | --- | --- |
| Q-PE-01 | REQ-PE-02: is "hold" a requirement or an implementation detail? | **Open.** The spec states both "hold" and "meaningful only when `valid_out=1`". Currently a soft check and passing. The spec owner needs to decide. |
| Q-PE-02 | `pe.sv` uses `DATA_WIDTH`, spec Section 3.1 calls it `ACT_WIDTH` | **Confirmed real** (cross-checked against spec v3.0 and v4.0). Only a naming mismatch; the documents or the RTL should be aligned. |
| Q-PE-03 | Reaction when `rst_n` falls mid-cycle | **Closed.** Spec Section 0.5 states asynchronous reset, the RTL is correct; PE-07 and SVA-05 confirm it. |

## 8. Completion criteria (vplan Section 11)

- [x] Every P0, P1 item has run and passed; PE-09 (P2) runs on Icarus.
- [x] Exhaustive PE-02: 65 536/65 536.
- [x] Functional coverage COV-01..07 reaches 100%.
- [x] Code coverage branch/toggle 100%; line 1/1 (see limitation 3).
- [x] Mutations M1..M8 are all caught.
- [x] No open bugs. Q-PE-01 and Q-PE-02 remain open but are spec questions, not bugs.

## 9. How to rerun

```bash
# cocotb + Icarus (one seed)
cd tb/pe && SEED=1 make
# SV bench + SVA + coverage (Verilator)
scripts/run_verilator.sh rtl/pe.sv build/vl_base cov && python3 scripts/pe_cov_report.py build/vl_base/coverage.dat
# multi-seed regression on both environments
scripts/regress_pe.sh 1 2 3 4 5
# mutation
python3 scripts/mutation_pe.py
# golden model self-check
cd model && python3 test_pe_model.py
```
