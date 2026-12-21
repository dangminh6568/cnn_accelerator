# Test plan for module `accumulator_bank` (8-column accumulator)

| Item | Content |
| --- | --- |
| Module | `accumulator_bank` (`rtl/accumulator_bank.sv`) |
| Requirement source | CONVX spec v4.0 Section 6.8 (same RTL as v3.0); Section 4.3 (bit budget); Sections 5.4, 5.5 (delay flags, valid bubbles) |
| Requirements covered | REQ-ACC-01, 02, 03, 04 |
| Status | v0.2 (executed; results in `docs/signoff_accumulator_bank.md`) |

## 1. Contract
**Ports:** `clk`, `rst_n` (async); `tree_valid_in`; `tree_in[8]` INT20; `first_in`, `last_in`; `acc_out[8]` INT32; `acc_out_valid`.

| REQ | Guarantee |
| --- | --- |
| REQ-ACC-01 | `tree_valid_in`: `acc_reg[j] <= (first_in ? 0 : acc_reg[j]) + tree_in[j]` (**sign-extended**) |
| REQ-ACC-02 | `tree_valid_in ∧ last_in` at N ⇒ `acc_out[j] = (first_in ? tree_in[j] : acc_reg[j] + tree_in[j])` and `acc_out_valid = 1` at N+1; in every other cycle `acc_out_valid = 0` |
| REQ-ACC-03 | 1-tap group (`first_in = last_in = 1`): `acc_out = tree_in`, independent of the old `acc_reg` |
| REQ-ACC-04 | `tree_valid_in = 0` ⇒ `acc_reg` holds its value (even when `first_in`/`last_in`/`tree_in` are junk or X) |
| Section 4.3 | A group has at most 200 taps × 131 072 = 26 214 400, which needs 26 bits; 32 bits are sufficient |

**The spec is silent (soft check, Q-ACC-01):** whether `acc_out` holds its value when `acc_out_valid = 0`; whether `acc_reg`/`acc_out` return to 0 after reset.

## 2. Scope
**In:** correct accumulation and **sign extension**; no width overflow; 1-tap group; valid bubbles; consecutive groups; async reset mid-group; X when `valid = 0`; no combinational input-to-output path.
**Out:** correct ordering of the `first_in`/`last_in` labels (the job of `control_fsm`); a wrong protocol (two `first_in` in a row without `last_in`) is undefined, so it is used only in random tests when it can be modeled.

## 3. Tests
| ID | Goal | Priority |
| --- | --- | --- |
| ACC-01 | Groups of 2..9 taps, different values per column; compare `acc_reg` at each tap | P0 |
| ACC-02 | **Sign**: negative tap at the start/middle/end, sums that change sign, signs alternating by column | P0 |
| ACC-03 | Consecutive 1-tap groups, right after a large group (acc_reg ≠ 0), interleaved with 2-tap groups | P0 |
| ACC-04 | Extreme long groups: 199/200 taps of ±131 072, alternating, 100+100; stress with 4000 taps of ±20 bits | P0 |
| ACC-05 | Bubbles of 1/2/3/5 cycles inside a group, junk on `tree_in`/`first_in`/`last_in` when `valid=0` | P0 |
| ACC-06 | Consecutive groups with and without gaps; isolating each column | P0 |
| ACC-08 | Async reset mid-cycle: mid-group, right after the last tap, when idle; new group right after release | P0 |
| ACC-09 | X (Icarus) on the inputs when `valid=0`; reset while the inputs are X | P1 |
| ACC-10 | Combinational path: check 1 ns after changing the inputs | P0 |
| ACC-11 | Long random: group length, bubbles, reset | P1 |

## 4. Assertions (`sva/accumulator_bank_sva.sv`, independent shadow model using explicit 64-bit signed numbers)
SVA-C1 valid delayed by exactly 1 (both directions); C2 `acc_out` correct when valid; C3 `acc_reg` = running sum; C4 `acc_reg` changes only when a valid tap arrives; C5 `acc_out` holds when not valid (soft); C6 async reset clears immediately.

## 5. Coverage
COV-C1 group length {1, 2, 3-8, 9-72, 73-200}; C2 (first,last) pair on valid cycles (4); C3 result class × column (7×8); C4 bubble {1, 2, 3+}; C5 state at reset (3 feasible bins; the bin (valid=1, mid-group) is impossible because valid rises only after the last tap); C6 consecutive groups with/without gap; C7 first tap right after reset; C8 isolating the 8 columns. Verilator code coverage + a self-counted toggle (`tree_in` 160, `acc_out` 256 bits).

## 6. Mutation (run on the fixed version, because the original has a bug)
MC1 `first_in` does not clear; MC2 remove the 1-tap group branch; MC3 acc_reg without valid; MC4 valid without `tree_valid_in`; MC5 last tap missing; MC6 sticky valid; MC7 24-bit acc_reg; MC8 synchronous reset; **MC9 reproduces the sign bug**; MC10, MC12 reset does not clear data (spec silent); MC11 `acc_out_valid = !first_in`; MC13 swapped operand order (equivalent).

## 7. Completion criteria
Every P0/P1 passes with many seeds in both environments (with the fixed RTL); coverage 100%; every non-equivalent mutant is caught; the bug found is reported with reproduction steps and a verified fix.
