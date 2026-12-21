# Test plan for module `adder_tree` (8→1 adder tree, 3 pipeline stages)

| Item | Content |
| --- | --- |
| Module | `adder_tree` (`rtl/adder_tree.sv`) |
| Requirement source | CONVX spec v3.0/v4.0 Section 6.7 (v4.0: unchanged); Sections 4.1, 4.3 (bit widths); Section 5.2 (latency); Section 0.5 (reset) |
| Requirements covered | REQ-TREE-01, REQ-TREE-02, REQ-TREE-03; OI-09 (only for `CIN_TILE = 8`) |
| Dependency | `pe_array` is signed off; this module receives its `product_out`. Multiplication is not re-verified |
| Status | v0.2 (executed; results in `docs/signoff_adder_tree.md`) |

## 1. Contract

**Ports:** `clk`, `rst_n` (async, low); `pe_valid_in`; `pe_in[8][8]` INT16 (`pe_in[i][j]`: row `i`, column `j`); `tree_out[8]` INT20; `tree_out_valid`.

**Behavior:** for each column `j` independently, add 8 elements as a tree: stage 1 (4 pairs `0+1, 2+3, 4+5, 6+7`, 17 bits), stage 2 (2 pairs, 18 bits), stage 3 (1 pair, 20 bits). Each stage updates its data only when that stage's valid flag is 1.

| REQ | Guarantee |
| --- | --- |
| REQ-TREE-01 | `pe_valid_in = 1` at cycle N ⇒ `tree_out[j] = Σ_i pe_in[i][j]` at cycle N+3, for every column `j` |
| REQ-TREE-02 | `tree_out_valid` = `pe_valid_in` delayed by 3 cycles |
| REQ-TREE-03 | The data of each stage **holds its value** when that stage's valid flag is 0 (the spec uses "shall", so this is checked **hard** at both the internal stages and `tree_out`) |
| Section 0.5 | `rst_n` is asynchronous; every valid flag goes to 0 immediately |

**What the spec does not say** (recorded as a question, requirements are not invented): whether the stage data return to 0 after reset (Q-TREE-01). The RTL goes to 0; the testbench treats a mismatch in the "no transaction since reset" state only as a **soft check**.

## 2. Scope

**In:** (a) correct addition, all 8 rows, correct column; (b) no width overflow at each stage; (c) latency and valid; (d) data hold at each stage; (e) async reset reaching every stage; (f) no combinational input-to-output path; (g) no X propagating out when `pe_valid_in = 0`.

**Out:** the `pe_in` values produced by the PE lie only in [−16256, +16384] (Section 4.1); the testbench still tries **the whole INT16 range** (−32768..32767) as a robustness check beyond the spec: 8×32767 and 8×(−32768) still fit in 20 bits, so the RTL must be right there too. `CIN_TILE ≠ 8` (OI-09, hand-written RTL, not verified).

**Point to note (reasoning):** addition is commutative, so **permuting rows within the same column is not observable** at the output port. A bug like "row 0 and row 2 swapped" is equivalent (not a functional bug). Conversely, a missing row, a duplicated row and a column mix-up **all show up** if the data is distinct enough.

## 3. Test list

| ID | Goal | Method | Priority |
| --- | --- | --- | --- |
| TREE-01 | Fingerprint | A different value for each `(i,j)`, a single pulse | P0 |
| TREE-02 | Isolate each lane | One-hot: only `pe_in[i][j]` non-zero (64 cases, alternating signs); only column `j` changes, other columns are 0. Catches a missing row and column mix-ups | P0 |
| TREE-03 | Arithmetic extremes | (a) all 8 rows = +16384 → 131072 (needs a full 19 bits); (b) = −16256; (c) upper half +16384, lower half 0 (stage 2 = 65536, needs 18 bits); (d) pair of +16384 (stage 1 = 32768, needs 17 bits); (e) INT16 range: all +32767, all −32768, alternating; (f) sums around 0, ±1; a different sample in each column | P0 |
| TREE-04 | Continuous random | valid every cycle, random `pe_in` (50% full INT16 range, 50% PE range biased toward the extremes) | P0 |
| TREE-05 | Valid patterns | Single pulses, gaps of 1..4, long runs, junk on `pe_in` when `valid=0` | P0 |
| TREE-06 | Data hold at each stage (REQ-TREE-03) | Observe `stg1_sum`, `stg2_sum`, `tree_out` through the wrapper; compare with the model in **every** cycle | P0 |
| TREE-07 | Async reset mid-cycle | Reset while the data is in: stage 1 only; stages 1+2; all 3 stages; just emerged; all 8 combinations of `(v1,v2,vout)`; no "ghost" valid after reset; a transaction right after reset release | P0 |
| TREE-08 | X (Icarus) | `pe_in` = X when `valid=0` does not contaminate any stage; reset while `pe_in` is X | P1 |
| TREE-09 | Combinational path | Re-check every output 1 ns after changing the inputs (still the old state) | P0 |
| TREE-10 | Long, random reset | 40 000 cycles, random 1..3-cycle resets | P1 |

## 4. Assertions (`sva/adder_tree_sva.sv`, Verilator)

| ID | Statement |
| --- | --- |
| SVA-T1 | `tree_out_valid` = `pe_valid_in` delayed by exactly 3 cycles (both directions) |
| SVA-T2 | `pe_valid_in` at N ⇒ every `tree_out[j]` at N+3 equals the column sum of `pe_in` at N |
| SVA-T3 | `tree_out` changes only when `tree_out_valid` (hold, REQ-TREE-03) |
| SVA-T4 | `stg1_sum` changes only when `valid_stg1` in the next cycle; `stg2_sum` changes only when `valid_stg2` in the next cycle |
| SVA-T5 | Async reset: every valid = 0 and `tree_out` = 0 immediately |
| SVA-T6 | No X/Z on `tree_out`, `tree_out_valid` (Icarus only; Verilator is 2-state) |

## 5. Coverage

**Functional (COV-T):**
| ID | Content | Target |
| --- | --- | --- |
| COV-T1 | Isolating each lane `(i,j)` | 64/64 |
| COV-T2 | Result class × column: {≥131000, large positive, small positive, 0, small negative, large negative, ≤−130000} | 7×8 |
| COV-T3 | Stage width extremes: stage 1 reaches ≥32768 and ≤−32769; stage 2 reaches ≥65536 and ≤−65537 (the highest bit of each stage is used) | 4 |
| COV-T4 | Run length (1, 2, 3-8, >8) / gap (1, 2, 3-8, >8) | 4 + 4 |
| COV-T5 | State at reset `(v1,v2,vout)` | 8/8 |
| COV-T6 | First transaction right after reset | ≥1 |

**Code:** Verilator (`--coverage`): line/branch/toggle of `adder_tree.sv`. This module has **no** repeated instances, so the Verilator figures are more meaningful for `pe_array`; wide-array toggle is still not reported, so there is a separate toggle counter: every bit of `pe_in` (1024) and `tree_out` (160) must go up and down.

## 6. Sampling convention
Same as `pe_array`: drive on the falling edge, sample on the falling edge after the rising edge; reset is asserted mid-cycle and released synchronously. Model: `model/adder_tree_model.py` (independent of the RTL, keeps each stage's state using Python integers with no bit truncation).

## 7. Mutation (run at the final step)
| ID | Deliberate defect | Expected |
| --- | --- | --- |
| MT1 | `stg1[1] = pe_in[2] + pe_in[2]` (duplicate row) | Caught |
| MT2 | `stg1[3] = pe_in[6]` (drop row 7) | Caught |
| MT3 | Column 3 of `stg1[0]` takes `pe_in[1][2]` (column mix-up) | Caught |
| MT4 | `stg1_sum` narrowed to 16 bits | Caught (extreme TREE-03d) |
| MT5 | `stg2_sum` narrowed to 17 bits | Caught (TREE-03c) |
| MT6 | Final adder truncated to 18 bits | Caught (TREE-03a) |
| MT7 | `valid_stg2 <= pe_valid_in` (valid early by 1 cycle) | Caught |
| MT8 | Stage 1 updates unconditionally (data hold lost) | Caught only thanks to the internal-stage check (TREE-06/SVA-T4), because at the output port it is **not observable** |
| MT9 | Synchronous reset | Caught (TREE-07) |
| MT10 | Reset does not clear `tree_out` | Caught (TREE-07) |
| MT11 | Stage 3 enabled by `valid_stg1` instead of `valid_stg2` | Caught (single pulse) |
| MT12 | `stg2[1] = stg1[2] + stg1[2]` | Caught |
| MT13 | Stage 2 enabled by `valid_stg2` instead of `valid_stg1` | Caught (single pulse) |
| MT14 | Row permutation inside a pair: `stg1[0]=pe_in[2]+pe_in[1]`, `stg1[1]=pe_in[0]+pe_in[3]` | **Equivalent at the output port** (commutativity). Initial expectation: survives. **Actual result:** caught, because the bench also compares the `stg1_sum` values with the model using exactly the spec pairs of Section 6.7 (`0+1, 2+3, ...`). With `PORT_ONLY=1` (looking only at the output port) it survives 9/9 tests, as predicted |

## 8. Completion criteria
Every P0/P1 passes with many seeds in both environments; COV-T reaches 100%; toggle is complete; mutation: every non-equivalent mutant is caught; MT14 (equivalent at the port) is clearly classified as caught only thanks to the internal-stage check.
