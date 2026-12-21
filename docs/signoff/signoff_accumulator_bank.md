# Sign-off report for module `accumulator_bank`

| Item | Content |
| --- | --- |
| Module | `accumulator_bank` (`rtl/accumulator_bank.sv`, original RTL **not modified**; the fix is in `rtl_fix/accumulator_bank_fixed.sv`) |
| Spec | CONVX v3.0/v4.0 Sections 6.8, 4.3 |
| Test plan | `docs/vplan_accumulator_bank.md` (v0.2) |
| Date | 2026-11-29 |
| Tools | Icarus + cocotb (4-state); Verilator 5.020 (SVA, coverage); Python |
| **Conclusion** | **FAILED with the original RTL: 1 High-severity bug found (BUG-ACC-01, see `docs/bug_ACC-01.md`).** With the fix: passed (5 seeds, coverage 100%, mutation 12/12). The design owner needs to apply the fix to the RTL. |

## 1. Run results

| Item | Original RTL | Fixed version |
| --- | --- | --- |
| Golden model self-test | PASS | PASS |
| cocotb (Icarus), 10 tests | **FAIL** (the first test `acc01_basic` at 35 ns) | 5/5 seeds PASS (10/10) |
| SV bench + SVA (Verilator) | **FAIL**: SVA-C3 fired at 45 ns, `acc_reg[0]=917504`, model `-131072` (= 2^20 − 131 072) | 5/5 seeds PASS, 0 errors, 0 assertions fired (113 234 cycles) |
| Self-counted toggle | | `tree_in` 160/160, `acc_out` 256/256 up and down |

Two independent environments give the same conclusion, so this is not a simulator or testbench fault. The golden model is written independently with Python integers and the SVA uses explicit 64-bit signed numbers.

## 2. The bug
**BUG-ACC-01**: `(first_in ? '0 : acc_reg[j]) + tree_in[j]` makes `tree_in` zero-extended instead of sign-extended (the unsigned `'0` drags the whole expression to unsigned). Every negative tap adds an extra 2^20 to `acc_reg`. Details, minimal reproduction and the fix: `docs/bug_ACC-01.md`.

## 3. Cross-check against the test plan (fixed version)
ACC-01..06, 08, 09, 10, 11: all pass. ACC-02 (sign) and ACC-04 (200 extreme taps, 4000 taps of ±20 bits) are the two key tests: ACC-02 catches the bug, ACC-04 proves 32 bits are sufficient (MC7, 24 bits, is caught).

## 4. Assertions (fixed version)
SVA-C1..C6: no violations. SVA-C5, C6 are partly soft checks (the spec is silent). X/Z checks only in cocotb/Icarus.

## 5. Coverage (fixed version)
- **Functional (5 seeds, 100%):** COV-C1 5/5; C2 4/4; C3 56/56; C4 3/3; C5 3/3; C6 2/2; C7 touched; C8 8/8.
- **Code (Verilator):** line 4/4, branch 6/6, toggle 678/678, 0 points untouched.
- Note: COV-C5 originally had 4 bins but one bin (valid=1 **and** mid-group) is architecturally **impossible**; I fixed the bin definition into 3 feasible bins instead of ignoring it. This is a correction of the coverage plan's error, not a lowering of the standard.

## 6. Mutation (on the fixed version)

| # | Deliberate defect | Result |
| --- | --- | --- |
| MC1 | `first_in` does not clear | Caught |
| MC2 | Drop the 1-tap group branch | Caught (ACC-03) |
| MC3 | `acc_reg` without valid | Caught (SVA-C4) |
| MC4 | `acc_out_valid` without `tree_valid_in` | Caught |
| MC5 | `acc_out` missing the last tap | Caught |
| MC6 | `acc_out_valid` stuck at 1 | Caught |
| MC7 | `acc_reg` narrowed to 24 bits | Caught (only ACC-04, as expected) |
| MC8 | Synchronous reset | Caught |
| MC9 | **Reproduces BUG-ACC-01** | Caught |
| MC10 | Reset does not clear `acc_reg` | Caught **only thanks to the soft check / SVA-C6** (spec silent, see Q-ACC-01) |
| MC11 | `acc_out_valid = !first_in` | Caught |
| MC12 | Reset does not clear `acc_out` | Caught **only thanks to the soft check / SVA-C6** (idem) |
| MC13 | Swap the operand order of the addition | Survived (equivalent, intentional) |

**Mutation score: 12/12 (non-equivalent).** MC10 and MC12 die only because I additionally check something the spec does not guarantee; if the spec owner decides the data need not return to 0 after reset, these two mutants become equivalent.

## 7. Limitations (stated plainly)
1. Mutation is 13 hand-written defects, run on the **fixed** version, not the original RTL.
2. Verilator is 2-state: X/Z is checked only on Icarus. Verilator stops at the first assertion (`$stop`), so with the original RTL it gives only the first error; the full error count comes from cocotb.
3. The bench observes `acc_reg` through the hierarchical reference `dut.acc_reg`; if it is renamed the wrapper does not compile.
4. Formal has not been run. For this module, formal (proving `acc_out` = the sum of the taps in the group, independent of sign) would close the problem completely and is worth doing.
5. A wrong `first_in`/`last_in` protocol (two `first_in` in a row without `last_in`) is not checked: it belongs to `control_fsm`.
6. The simulation flow runs with `-Wno-lint`. I tried `verilator --lint-only -Wall` on the original RTL: there are 3 WIDTHEXPAND warnings, one at the faulty line (line 35) but two at line 41, which is the **correct** line, and no warning mentions sign. So lint only hints and does not point at the bug by itself; simulation with negative data is what catches it.
7. Reset is released only on the falling clk edge (REQ-SYS-04).

## 8. Open questions

| ID | Content | Status |
| --- | --- | --- |
| Q-ACC-01 | The spec does not say `acc_out` holds its value when `acc_out_valid = 0`, nor that `acc_reg`/`acc_out` return to 0 after reset. The RTL does both. The spec owner needs to decide. | Open |
| Q-ACC-02 | Apply BUG-ACC-01's fix to the RTL (needs the design owner's decision). Then rerun everything on the officially fixed RTL | **Open, blocks sign-off of the original RTL** |
| Q-ACC-03 | This defect pattern (a ternary mixing an unsized literal with signed operands) should be reviewed in the modules not yet verified, especially `post_processing` (many signed additions). I have **not** read those modules; this is only a recommendation | Proposed |

## 9. Lessons
- **Wrong at the block boundary.** `pe` and `adder_tree` were already correct; the defect appears only when negative values pass through accumulation. Block testbenches must use **signed** data everywhere, not only in the block that generates the sign.
- **Two simulators and two independent models** giving the same result is the fastest way to rule out "a testbench error".
- **After fixing, the fix must be verified**: the bug is confirmed when the fix makes both benches pass, and MC9 (reproducing exactly the defect) is caught.
- **A ternary with an unsized literal** is a classic trap: the type and sign of the whole expression are decided by both branches.

## 10. Completion criteria

- [x] Every P0/P1 passes 5 seeds in both environments (fixed version).
- [x] Coverage 100%; toggle complete.
- [x] Mutation 12/12; MC13 equivalent with explanation.
- [ ] **BUG-ACC-01 is still open in the original RTL** (a verified fix exists).

## 11. How to rerun
```bash
cd tb/accumulator_bank && SEED=1 make                               # original RTL: FAIL, bug evidence
ACC_RTL=$PWD/../../rtl_fix/accumulator_bank_fixed.sv SEED=1 make     # fixed version: PASS
scripts/run_verilator_acc.sh rtl_fix/accumulator_bank_fixed.sv build/vl_acc_fix cov
ACC_RTL=$PWD/rtl_fix/accumulator_bank_fixed.sv scripts/regress_acc.sh 1 2 3 4 5
python3 scripts/mutation_accumulator_bank.py
```
