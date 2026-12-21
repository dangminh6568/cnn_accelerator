# Test plan for module `pe_array` (8×8 PE array)

| Item | Content |
| --- | --- |
| Module | `pe_array` (`rtl/pe_array.sv`), containing 64 `pe` instances |
| Requirement source | CONVX spec v3.0 Section 6.6 (v4.0 states `pe_array` is unchanged); Section 2.4 (lane layout); Section 0.5 (reset) |
| Requirements covered | REQ-PEA-01, REQ-PEA-02; the behavior part of Section 6.6 ("`act_in[i]` is broadcast to the whole row `i`", "`valid_out` is taken from PE[0][0] because every PE has the same latency") |
| Dependency | `pe` is signed off (`docs/signoff_pe.md`). This test plan does **not** re-verify the arithmetic of a single PE; it verifies the **wiring** between the 64 PEs |
| Status | v0.2 (executed; results in `docs/signoff_pe_array.md`) |

---

## 1. Module contract

**Ports:** `clk`, `rst_n` (async, active low); `valid_in`; `act_in[8]` (INT8); `weight_in[8][8]` (INT8); `product_out[8][8]` (INT16); `valid_out`.

**Layout:** `act_in[i]` is input channel `i` (row `i`), `weight_in[i][j]` goes with cin lane `i` and cout lane `j` (column `j`). `product_out[i][j]` is the product of PE `[i][j]`.

**Behavior (spec):** 64 `pe`, each with 1-cycle latency. `act_in[i]` is broadcast to the whole row `i`. `weight_in[i][j]` reaches exactly PE `[i][j]`. `valid_out` is taken from PE `[0][0]`.

**Assumptions at the inputs**
- `rst_n` is released synchronously to `clk` (REQ-SYS-04).
- `act_in`, `weight_in` are meaningful only when `valid_in = 1`; in cycles with `valid_in = 0` they may take any value (including X).
- There is no back-pressure: `valid_in` may be 1 consecutively.

**Guarantees at the outputs**

| REQ | Guarantee |
| --- | --- |
| REQ-PEA-01 | `valid_in = 1` at cycle N ⇒ `product_out[i][j] = act_in[i] × weight_in[i][j]` at cycle N+1, for **every** `(i, j)` |
| REQ-PEA-02 | `valid_out` = `valid_in` delayed by 1 cycle |
| Section 6.6 | Every PE has the same latency, so `valid_out` of PE[0][0] represents the whole array |
| Inherited from `pe` | Async reset sets every `product_out` and `valid_out` to 0 (REQ-PE-03); `product_out` holds its old value when `valid_in = 0` and is meaningful only when `valid_out = 1` (REQ-PE-02) |

## 2. Scope

**In scope:** correct addressing of the 64 paths (row broadcast, per-PE weight, products landing in the right position), latency and valid at array level, reset reaching **every** PE, PEs being independent of each other, no X propagating out when `valid_in = 0`.

**Out of scope:**
- Single-PE arithmetic (signed off in `pe`); here it is only re-run exhaustively because it is cheap and catches per-PE wiring errors.
- Variation of `CIN_TILE`/`COUT_TILE`: the spec fixes 8×8 (OI-09 concerns only `adder_tree`). Other configurations are not verified.
- Coupling with `adder_tree`, timing checks, area.

**The key point of this module.** The 8×8 array is **square**, so many wiring errors still **compile** and have the right size (swapped `i`/`j`, swapped columns, wrong row connected). Only data reveals them, so the stimulus must make **each PE receive a pair of values different from every other PE**.

## 3. Test plan table

Priority: **P0** mandatory, **P1** should have, **P2** if time remains or special tools are needed.

| ID | Feature | REQ | Stimulus | Check | Coverage | Priority |
| --- | --- | --- | --- | --- | --- | --- |
| PEA-01 | **Fingerprint** of each PE: each PE has a different product | PEA-01 | `act[i] = 2i+3`, `weight[i][j] = 8i+j+1`; one transaction followed by a few idle cycles | Scoreboard on all 64 lanes + SVA-A1 | Smoke | P0 |
| PEA-02 | **Isolate weight** (one-hot): only PE `[i][j]` has a non-zero weight, every act ≠ 0 | PEA-01 | 64 transactions, each enabling exactly 1 PE | Only lane `[i][j]` is non-zero, the other 63 lanes are 0 | COV-A3a: 64 bins | P0 |
| PEA-03 | **Isolate act** (row one-hot): only `act[i] ≠ 0`, every weight ≠ 0 | PEA-01 + Section 6.6 | 8 transactions, each enabling exactly 1 row | Only row `i` (8 lanes) is non-zero | COV-A3b: 8 bins | P0 |
| PEA-04 | **Exhaustive for all PEs simultaneously**: within 65 536 cycles, **each PE** sees all 65 536 (weight, act) pairs, yet in each cycle the 64 PEs receive 64 different pairs | PEA-01 | `a = ((n>>8) + c_i) & 255`, `w = ((n & 255) + d_ij) & 255` with `c_i`, `d_ij` distinct per row/PE | Per-cycle scoreboard, all 64 lanes | COV-A2: 64 PEs × 49 classes = 3136 bins | P0 |
| PEA-05 | Random valid with gaps, random data on all 64 PEs, junk when `valid_in = 0` | PEA-01, 02 | run 1..16, gap 1..16; junk includes extremes | Cycle-accurate scoreboard (64 lanes + `valid_out`) | COV-A4 (run), COV-A5 (gap) | P0 |
| PEA-06 | `valid_out` = `valid_in` delayed by 1; no ghost valid | PEA-02 | Single pulses, long gap runs, valid–rest–valid | SVA-A2, SVA-A3 | Gap bins = 1, 2, 3–8, >8 | P0 |
| PEA-07 | **Every PE has the same latency** (Section 6.6 behavior) | Section 6.6 | Every scenario above | `valid_out` of **each** PE = `valid_out` of the array, every cycle (a look-inside check, SVA-A6 and a check inside cocotb) | Touched | P0 |
| PEA-08 | Async reset reaches **every** PE, mid-cycle | Inherited PE-03 | Put the 64 lanes in a non-zero state, then drop `rst_n` mid-cycle, keep `valid_in = 1` during reset, release synchronously, send the first transaction | All 64 lanes and `valid_out` go to 0 immediately (SVA-A5); no transaction slips through reset | COV-A6: 8 bins (`valid_in` × `valid_out` × any lane ≠ 0); COV-A7 | P0 |
| PEA-09 | Hold the value when `valid_in = 0` (**soft** check, inherited from REQ-PE-02) | PE-02 | Junk when `valid_in = 0` | The 64 lanes do not change (SVA-A4); a failure is recorded as a spec question | Touched | P1 |
| PEA-10 | Long combined run with random reset | PEA-01..02 | valid, data and reset are all random | Cycle-accurate scoreboard, the model models reset | All of Section 5 | P1 |
| PEA-11 | No X/Z propagating out (needs a 4-state simulator) | Inherited PE-09 | X on `act`/`weight` when `valid_in = 0`; after reset; initialization cycles | Every `product_out`, `valid_out`, `pe_valids` is free of X after reset; no X when `valid_out = 1` | Touched | P2 |

**Note on PEA-04.** This is the highest-value item. Since `act_in[i]` is shared across a row but `weight_in[i][j]` differs by column, two PEs in the same row see the same `act` but different `weight`; two PEs in different rows see different `act`. The offsets `c_i`, `d_ij` are chosen so that no two PEs see the same pair in the same cycle, so a wiring error between two PEs always changes the result. Each PE still walks all 65 536 pairs because `(n>>8, n&255)` runs through all 256×256 and adding an offset is a bijection.

**Note on PEA-07 and PEA-09.** These two items are **look-inside checks** (`valid_out` of each PE): the array's `valid_out` is taken only from PE[0][0], so from the outside a different PE with an offset valid is **not observable**. Spec Section 6.6 explicitly says "every PE has the same latency", so checking it is checking a sentence of the spec; but if it is later regarded as a mere implementation detail, the corresponding defect becomes "equivalent at system level" (see mutation MA7).

## 4. Assertions (SVA, Verilator)

| ID | Property | REQ |
| --- | --- | --- |
| SVA-A1 | For each `(i, j)`: `valid_in \|=> product[i][j] == act_prev[i] × weight_prev[i][j]` (64 assertions, generated with `generate`) | PEA-01 |
| SVA-A2 | `valid_in \|=> valid_out` | PEA-02 |
| SVA-A3 | `!valid_in \|=> !valid_out` | PEA-02 |
| SVA-A4 | `!valid_in \|=> $stable(product_flat)` (**soft** check) | PE-02 |
| SVA-A5 | Async reset clears every `product` and `valid_out` right after the falling edge of `rst_n` and throughout the reset | PE-03 |
| SVA-A6 | `pe_valids == {64{valid_out}}` (every PE has the same valid as the array) | Section 6.6 |

The properties have `disable iff (!rst_n)` except SVA-A5. SVA-A1 uses the registers `act_q`, `weight_q` (sampled on the rising edge) instead of `$past` to avoid width errors in signed multiplication.

## 5. Coverage

**Functional**

| ID | Content | Bins |
| --- | --- | --- |
| COV-A1 | Each PE has received a transaction with both `act` ≠ 0 and `weight` ≠ 0 | 64 |
| COV-A2 | Each PE × `weight` class × `act` class (7 classes per side, as COV-01 of `pe`) | 64 × 49 = 3136 |
| COV-A3a | Each PE isolated (exactly 1 non-zero weight) | 64 |
| COV-A3b | Each row isolated (exactly 1 non-zero `act`) | 8 |
| COV-A4 | Length of runs of `valid_in = 1` | 1, 2, 3–8, >8 |
| COV-A5 | Length of gaps of `valid_in = 0` | 1, 2, 3–8, >8 |
| COV-A6 | State at reset: `valid_in` × `valid_out` × (any lane ≠ 0) | 8 |
| COV-A7 | First transaction right after reset release | touched |

**Code coverage:** line, branch, toggle of `pe_array.sv` and `pe.sv` (Verilator).

**Verified limits of Verilator (do not over-read the 100% figure):** (1) the coverage of the 64 PEs is **merged** into one set of points (`row[*].u_pe`), so 100% only says *some* PE touched that point, not that every PE did; (2) there are **no toggle points** for `weight_in` and `product_out` of `pe_array` (wide arrays are skipped). Therefore: **per-PE** evidence comes from functional coverage COV-A1..A3 and from mutation; the requirement "every bit of `product_out` (64 × 16 = 1024 bits), `weight_in` (512 bits), `act_in` (64 bits) toggles 0↔1" is measured by a **separate toggle counter** in `tb_pe_array.sv` and is a condition for PASS.

## 6. Checking mechanism (scoreboard)

A cycle-accurate model, written **independently** of the RTL and independently of the `pe` model:

```text
state: prod[8][8], valid
on each rising edge:
    rst_n = 0:   prod = 0 (all 64);  valid = 0
    otherwise:   valid = valid_in
                 if valid_in: prod[i][j] = act[i] * weight[i][j]   (Python integer)
                 # valid_in = 0: prod holds (soft check)
compare: valid_out is always compared; the 64 lanes are compared only when valid_out = 1 (when = 0: separate soft check)
```

**Model self-check:** compare with `numpy.outer` and with **an array of 64 `PEModel`** (the model of the signed-off `pe`) on the same stimulus; the two independent implementations must match every cycle.

**Sampling convention:** same as `pe` (drive after the falling edge, sample before the rising edge; reset is asserted mid-cycle).

**Check "no combinational input-to-output path" (mandatory).** Sampling on the falling edge right after the rising edge **cannot distinguish** a combinational `valid_out` (`= valid_in`) from a `valid_out` delayed by 1 cycle, because `valid_in` has not changed yet at that point. Therefore, after driving the new inputs on the falling edge, wait 1 ns and check that the outputs are **still the old state** (`valid_out`, `pe_valids`, the 64 lanes). This was discovered when mutation MA9 was caught only through side effects (the reset test, SVA-A3) and not by the main scoreboard.

## 7. Environment

- SV wrapper `pe_array_wrap` flattens the ports (`act_flat`, `weight_flat`, `product_flat`, `pe_valids`).
- cocotb + Icarus: the entire scoreboard, functional coverage, X tests.
- SV bench + SVA on Verilator: assertions, code coverage.
- The seed is printed to the log for reproduction.

## 8. Points that are easy to get wrong in the RTL (added after reading `pe_array.sv`)

1. The array is square so `act_in[i]` ↔ `act_in[j]` and `weight_in[i][j]` ↔ `weight_in[j][i]` both compile → caught by PEA-01/04.
2. `valid_out` is taken only from `valid_out_mat[0][0]`; the other 63 valids are used by nobody so errors in them do not show outside → PEA-07 (look-inside check).
3. `rst_n` is connected separately for each PE inside `generate`; a missing reset on one PE shows only if **that PE holds a non-zero value** at reset → PEA-08 must prepare every lane ≠ 0.
4. `valid_in` is also connected separately for each PE; a PE with a wrong `valid_in` will update when there is no transaction → PEA-09, PEA-11.
5. The indices of `product_out[i][j]` and `weight_in[i][j]` share the same `i, j` of the `generate`; a mismatched index on one PE shows when isolating that PE → PEA-02.

## 9. Mutation

Copy `pe_array.sv`, insert one defect at a time, and rerun the test suite. **Every non-equivalent defect shall make at least one test fail.**

| # | Deliberate defect | Item expected to catch it |
| --- | --- | --- |
| MA1 | Swap the broadcast: `act_in[j]` instead of `act_in[i]` | PEA-01, 03, 04 |
| MA2 | Swap the weight: `weight_in[j][i]` | PEA-01, 02, 04 |
| MA3 | `valid_out` taken from PE[7][7] instead of PE[0][0] | **Expected equivalent** (every PE has the same valid) |
| MA4 | PE[7][7] has `rst_n` tied to 1 | PEA-08 |
| MA5 | PE[3][5] takes the weight of PE[3][4] | PEA-02, 04 |
| MA6 | Row 7 takes `act_in[6]` | PEA-03, 04 |
| MA7 | PE[4][4] has `valid_in` tied to 1 | PEA-07, 09, 11 (**not** exposed at `valid_out`/`product_out` when `valid_out = 1`) |
| MA8 | Swap the output columns: `product_out[i][COUT-1-j]` | PEA-01, 02, 04 |
| MA9 | `valid_out = valid_in` (latency 0) | PEA-06, SVA-A2 |
| MA10 | PE[1][6] takes `act_in[2]` instead of `act_in[1]` | PEA-02, 04 |

## 10. Open questions

- **Q-PEA-01.** Should "every PE has the same latency" (Section 6.6) be treated as a verifiable requirement or only as a design rationale? It is currently checked as a hard look-inside check. If it is only a design rationale, MA7 and the PEA-07 check become supplementary checks.
- **Q-PEA-02.** REQ-PEA-01/02 speak only about `valid_in = 1` and about `valid_out`; they say nothing about `product_out` when `valid_in = 0`. The "hold" check (PEA-09) is inherited from `pe` and is a soft check.
- **Q-PEA-03.** `pe_array.sv` uses `DATA_WIDTH`; the spec calls it `ACT_WIDTH` (the same issue as Q-PE-02).

## 11. Completion criteria

- [ ] Every P0 and P1 item runs and passes; PEA-11 runs, or the reason for skipping it is stated.
- [ ] Exhaustive PEA-04: 65 536 cycles, 64 lanes every cycle, no mismatch.
- [ ] Functional coverage COV-A1..A7 reaches 100%.
- [ ] Code coverage of branch/toggle is 100%, or the missing part is explained.
- [ ] Every non-equivalent mutant is caught; surviving mutants must be analyzed (equivalent, or a hole in the test plan).
- [ ] No open bugs remain; the Q-PEA-xx questions are answered or noted.

## 12. Traceability REQ → test

| REQ | Test | Assertion | Coverage |
| --- | --- | --- | --- |
| REQ-PEA-01 | PEA-01, 02, 03, 04, 05, 10 | SVA-A1 | COV-A1, A2, A3a, A3b |
| REQ-PEA-02 | PEA-05, 06, 10 | SVA-A2, A3 | COV-A4, A5 |
| Section 6.6 (broadcast, representative valid) | PEA-03, 04, 07 | SVA-A6 | COV-A3b |
| Inherited PE-02/03 | PEA-08, 09, 11 | SVA-A4, A5 | COV-A6, A7 |
