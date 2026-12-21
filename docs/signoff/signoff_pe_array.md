# Sign-off report for module `pe_array`

| Item | Content |
| --- | --- |
| Module | `pe_array` (`rtl/pe_array.sv`, 64 `pe` in `generate row[i].col[j]`), original RTL, **not modified** |
| Spec | CONVX v3.0 Section 6.6; v4.0 states `pe_array` is unchanged, so the results apply to both |
| Test plan | `docs/vplan_pe_array.md` (v0.2) |
| Tools | Icarus Verilog + cocotb (4-state); Verilator 5.020 (SVA, coverage); Python + numpy |
| **Conclusion** | **Passed.** No RTL bug found. Every test plan item has run and passed, functional coverage 100%, mutation 9/9 (MA3 survives as expected because it is equivalent). Limitations are listed in Section 6. |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS (cross-checked against 64 `PEModel` and numpy) |
| cocotb (Icarus), 9 tests, seeds 1..5 | 5/5 seeds PASS (9/9 tests, ALL_COV=1) |
| SV bench + SVA (Verilator), seeds 1..5 | 5/5 seeds PASS, 0 scoreboard errors, 0 assertions fired |
| Exhaustive PEA-04 | Each PE sees all 65 536 pairs, and no two PEs share a pair in the same cycle |
| Cycles (seed 1) | 177 251 (SV bench) |

## 2. Cross-check against the test plan

| ID | Test | Result |
| --- | --- | --- |
| PEA-00 | `pea00_model_crosscheck` | Pass |
| PEA-01 | `pea01_fingerprint` (per-lane fingerprint) | Pass |
| PEA-02, 03 | `pea02_03_isolation` (one-hot weight, one-hot act row) | Pass |
| PEA-04 | `pea04_exhaustive` | Pass |
| PEA-05, 06, 07 | `pea05_06_07_random_valid` (random valid, junk when valid=0) | Pass |
| PEA-08 | `pea08_reset` (async reset mid-cycle) | Pass |
| PEA-10 | `pea10_random_with_reset` (60 000 cycles) | Pass |
| PEA-11 | `pea11_x_propagation` (Icarus) | Pass |
| Combinational input-to-output path check | In `cycle()` of cocotb and `cyc()` of the SV bench | Pass |

## 3. Assertions (`sva/pe_array_sva.sv`)

SVA-A1 (64 lanes multiply correctly), A2, A3 (valid_out delayed by 1 cycle), A4 (hold, soft check), A5 (reset clears everything), A6 (`pe_valids == {64{valid_out}}`): no violations in all 5 seeds.

## 4. Coverage

- **Functional COV-A1..A7:** 100% in all 5 seeds.
- **Self-counted toggle** (SV bench): all bits of `product` (1024), `weight` (512), `act` (64), each bit went up to 1 and down to 0; PASS requires this.
- **Verilator code coverage:** merges the 64 PEs into `row[*].u_pe` and creates no toggle for wide arrays (checked in `coverage.dat`). Therefore 100% there only shows that "each point was touched by some PE", and does **not** prove each PE individually. Per-PE evidence comes from COV-A1..A3, PEA-04 and the separate toggle counter.

## 5. Mutation

"Caught" condition: a test fails or an SVA fires; compile errors do not count.

| # | Deliberate defect | cocotb | Verilator | Result |
| --- | --- | --- | --- | --- |
| MA1 | Broadcast `act_in[j]` instead of `act_in[i]` | 8 tests fail | SVA-A1 | Caught |
| MA2 | Weight transposed `[j][i]` | 8 tests fail | SVA-A1 | Caught |
| MA3 | `valid_out` taken from PE[7][7] | no | no | **Survived, equivalent** (every PE has the same valid) |
| MA4 | PE[7][7] has `rst_n` tied to 1 | 5 tests fail | SVA-A5 | Caught |
| MA5 | PE[3][5] takes the weight of [3][4] | 8 tests fail | SVA-A1 | Caught |
| MA6 | Row 7 takes `act_in[6]` | 8 tests fail | SVA-A1 | Caught |
| MA7 | PE[4][4] `valid_in` tied to 1 | 8 tests fail | SVA-A6 | Caught |
| MA8 | Swap output columns | 8 tests fail | SVA-A1 | Caught |
| MA9 | `valid_out = valid_in` (latency 0) | 8 tests fail | SVA-A3 | Caught |
| MA10 | PE[1][6] takes `act_in[2]` | 8 tests fail | SVA-A1 | Caught |

**Mutation score: 9/9 (non-equivalent).**

## 6. Limitations (stated plainly)

1. Verilator code coverage is merged per module and lacks wide-array toggle (Section 4); a separate counter must be used.
2. Only the Icarus/cocotb flow sees X/Z; Verilator is 2-state.
3. Mutation is 10 hand-written defects, not an automatic tool.
4. Formal has not been run. For a module that is only wiring plus 64 exhaustively tested PEs, the added value is low.
5. Reset is released only on the falling clk edge (consistent with REQ-SYS-04); releasing right at the rising edge is not tried.
6. The testbench uses a port-flattening wrapper (`pe_array_wrap.sv`) and the hierarchical reference `dut.row[i].col[j].u_pe.valid_out` to obtain `pe_valids`; if the generate block names change, the wrapper must be fixed.

## 7. Open questions

| ID | Content | Status |
| --- | --- | --- |
| Q-PEA-01 | `valid_out` is taken only from PE[0][0]; spec Section 6.6 allows this because every PE has the same `valid_in`. Does this constraint need to become an explicit requirement (MA3 is equivalent)? | Open, spec question |
| Q-PEA-02 | The "hold when valid_in=0" check is soft (inherited from Q-PE-01) | Open |
| Q-PEA-03 | The parameter names `COUT_TILE`/`ACT_WIDTH` differ between spec and RTL and need to be aligned as in Q-PE-02 | Open |

## 8. Lessons

- **Icarus:** an unpacked-array output port connected to a `logic` variable gives X; it must be declared `wire`. The PE data was correct but `product_flat` was still X, which looked like a DUT bug but was really a testbench error.
- **Combinational-path blind spot:** sampling on the falling edge cannot distinguish a combinational `valid_out` from a registered one. MA9 was initially caught only indirectly; adding the `/comb` check right after changing the inputs made the main scoreboard catch it. Lesson: mutation testing exposes holes in the testbench itself.
- **My own process mistake:** I overwrote `rtl/pe_array.sv` and the old wrapper without reading them first, which made the wrapper lose `pe_valids`. This was detected, restored, and the whole suite rerun. Always read an existing file before overwriting it.
- **The 8×8 square array:** row/column permutations still compile; only distinguishing data exposes them, so walking-one and exhaustive tests with a per-PE offset are needed.

## 9. Completion criteria

- [x] Every PEA item runs and passes in both environments, 5 seeds.
- [x] Functional coverage 100%; toggle complete.
- [x] Mutation 9/9, MA3 equivalent with explanation.
- [x] No open bugs; Q-PEA-01..03 are spec questions.

## 10. How to rerun

```bash
cd tb/pe_array && SEED=1 make
scripts/run_verilator_pea.sh rtl/pe_array.sv build/vl_base cov
scripts/regress_pea.sh 1 2 3 4 5
python3 scripts/mutation_pe_array.py
```
