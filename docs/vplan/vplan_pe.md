# Test plan for module `pe` (Processing Element)

| Item | Content |
| --- | --- |
| Module | `pe` (`pe.sv`) |
| Requirement source | CONVX spec v3.0, Section 6.5; Section 0.5 (reset); Section 4.1 (data types) |
| Requirements covered | REQ-PE-01, REQ-PE-02, REQ-PE-03 |
| Status | **v0.2 — executed and signed off**, see `signoff_pe.md`. Valid for both Spec v3.0 and v4.0 (`pe` is unchanged, Appendix C.1 of v4.0). |
| How to read | Every item is derived from the **spec**. The RTL is used only to add points that are easy to get wrong (Section 8, mutation). |

---

## 1. Module contract

**Ports:** `clk`, `rst_n` (async, active low); `valid_in`; `weight_in`, `act_in` (INT8, signed); `data_out` (INT16, signed); `valid_out`.

**Behavior (spec):** a 1-stage pipeline, latency L = 1. `valid_in = 1` at cycle N gives `data_out = weight_in × act_in` and `valid_out = 1` at cycle N+1.

**What the module may assume at its inputs**
- `rst_n` is released synchronously to `clk` (REQ-SYS-04).
- `weight_in`, `act_in` are meaningful only when `valid_in = 1`. Their values in cycles with `valid_in = 0` are **arbitrary**, so the stimulus is allowed (and should) put junk there.
- There is no back-pressure: `valid_in` may be 1 in every consecutive cycle.

**What the module shall guarantee at its outputs**

| REQ | Guarantee |
| --- | --- |
| REQ-PE-01 | `valid_in = 1` at N ⇒ `data_out = weight_in × act_in` (16-bit signed, no overflow) and `valid_out = 1` at N+1 |
| REQ-PE-02 | `valid_in = 0` at N ⇒ `valid_out = 0` at N+1; `data_out` keeps its old value and is meaningful only when `valid_out = 1` |
| REQ-PE-03 | After reset: `data_out = 0`, `valid_out = 0` |

## 2. Scope

**In scope:** correctness of the signed multiplication, latency, the valid protocol, reset behavior, independence from junk data.

**Out of scope (belongs to another test plan or is not verified):**
- Broadcast of `act_in` along rows and taking `valid_out` from PE[0][0] → belongs to the `pe_array` test plan.
- Parameter variation (`DATA_WIDTH`, `RESULT_WIDTH`): the spec fixes 8/16, this is not a requirement.
- Timing, area, power.

## 3. Test plan table

Priority: **P0** mandatory, **P1** should have, **P2** if time remains or special tools are needed.

| ID | Feature | REQ | Stimulus | Check | Coverage | Priority |
| --- | --- | --- | --- | --- | --- | --- |
| PE-01 | Single multiplication and 1-cycle latency | PE-01 | Reset, then exactly 1 cycle of `valid_in = 1` with a few fixed pairs: (3,4), (−3,4), (3,−4), (−3,−4), (0,5) | Scoreboard + SVA-01, SVA-02 | Smoke | P0 |
| PE-02 | **Exhaustive** over every (weight, act) pair: 256 × 256 = 65 536 | PE-01 | `valid_in = 1` every consecutive cycle, sweeping all pairs; including extremes (−128)×(−128)=16384, (−128)×127=−16256, 127×127, 0, ±1 | Per-cycle scoreboard against the model | Operand cross (Section 5) reaches 100% | P0 |
| PE-03 | Random valid pattern with gaps | PE-01, PE-02 | Random `valid_in` (run 1..16, gap 1..16); random data | Cycle-accurate scoreboard (both `data_out` and `valid_out`) | Run-length and gap bins | P0 |
| PE-04 | No "ghost" valid | PE-02 | Single 1-cycle pulses; long runs of `valid_in = 0`; valid, rest, valid | SVA-02, SVA-03 | Gap bins = 1, 2, 3–8, >8 | P0 |
| PE-05 | Junk data when `valid_in = 0` has no effect | PE-02 | In cycles with `valid_in = 0`, random `weight_in` and `act_in` (including extremes) | `data_out` does not change (SVA-04) and is still correct in the following transaction | Touched | P1 |
| PE-06 | Value after reset | PE-03 | Reset before any transaction; reset after `data_out ≠ 0` | `data_out = 0`, `valid_out = 0` (SVA-05) | State-before-reset bins | P0 |
| PE-07 | **Asynchronous** reset mid-cycle | PE-03, Section 0.5 | Drop `rst_n` in the **middle of a cycle** (not coinciding with a clk edge) when `valid_out = 1` and `data_out ≠ 0`; keep `valid_in = 1` throughout the reset; release reset synchronously and then send the first transaction | Both outputs go to 0 immediately (SVA-05); no transaction slips through during reset; the first transaction after reset is correct | Cross (`valid_in`, `valid_out`, `data_out = 0?`) at reset time: 8 bins | P0 |
| PE-08 | Combined test with random reset | PE-01..03 | Long run: random valid, random data, occasional reset at random times | Cycle-accurate scoreboard, the model also models reset | All of Section 5 | P1 |
| PE-10 | No combinational input-to-output path (**added in v0.2** after mutation M4) | PE-01, Section 0.3 | After changing `valid_in`/`weight_in`/`act_in` between two rising edges, wait 1 ns and then sample | The output has **not** changed yet (still the old model state); catches a 0-cycle latency that sampling on the falling edge cannot distinguish | Every cycle of every test | P0 |
| PE-09 | No X/Z (needs a 4-state simulator) | PE-02, PE-03 | Put X on `weight_in`/`act_in` when `valid_in = 0`; check the outputs after reset | `valid_out` is not X after reset; `data_out` is not X after reset and when `valid_out = 1` (SVA-06) | Touched | P2 |

**Note on PE-02.** The PE has only 16 bits of data input, so exhaustive testing is feasible (65 536 cycles, a few seconds). Exhaustive testing replaces both "boundary tests" and "random" on the arithmetic side, so PE-02 is the highest-value item of this module. Only a named list of extremes (inside PE-02) should be kept so that failure logs are easy to read.

**Note on PE-05.** REQ-PE-02 says `data_out` "keeps its value" but also says it is "meaningful only when `valid_out = 1`". `adder_tree` latches data only when `pe_valid_in = 1`, so nobody downstream uses the hold behavior. In v0.1 I treated "keeps its value" as a soft check; in v0.2 it was **changed to a hard requirement** because the sentence of REQ-PE-02 in the spec states "keeps the old value" inside the requirement itself (see Q-PE-01).

**Note on PE-09.** Verilator is a 2-state simulator with no X/Z. This item must run on Icarus Verilog (4-state), or be skipped with an explicit note that it is not verified.

## 4. Assertions (SVA)

| ID | Property | Suggested form | REQ |
| --- | --- | --- | --- |
| SVA-01 | Multiplication value correct and signed | `valid_in \|=> data_out == 16'(signed'($past(weight_in)) * signed'($past(act_in)))` | PE-01 |
| SVA-02 | 1-cycle latency when valid | `valid_in \|=> valid_out` | PE-01 |
| SVA-03 | No ghost valid | `!valid_in \|=> !valid_out` | PE-02 |
| SVA-04 | Hold the value when not valid (soft check) | `!valid_in \|=> $stable(data_out)` | PE-02 |
| SVA-05 | Asynchronous reset clears the outputs | Immediate check right after the falling edge of `rst_n` (no clocked property) and throughout the reset: `data_out == 0 && valid_out == 0` | PE-03 |
| SVA-06 | No X/Z (4-state simulator only) | `!$isunknown(valid_out)` after reset; `valid_out \|-> !$isunknown(data_out)` | PE-02, 03 |

Every property from SVA-01 to SVA-04 has `disable iff (!rst_n)`. Assertions SVA-01 and SVA-02 duplicate the scoreboard's function. This is **deliberate**: two independent mechanisms catching the same defect help reveal if one of them is written wrong.

## 5. Coverage

**Functional coverage**

| ID | Content | Bins |
| --- | --- | --- |
| COV-01 | Value class of `weight_in` and of `act_in` (each) | {−128}, {−127..−2}, {−1}, {0}, {1}, {2..126}, {127} |
| COV-02 | Cross `weight_in` × `act_in` on valid cycles | 7 × 7 = 49 bins |
| COV-03 | Result class | {16384 (max)}, {−16256 (min)}, <0, =0, >0 |
| COV-04 | Length of consecutive `valid_in = 1` runs | 1, 2, 3–8, >8 |
| COV-05 | Length of `valid_in = 0` gaps | 1, 2, 3–8, >8 |
| COV-06 | State at the time of reset | `valid_in` × `valid_out` × (`data_out` = 0 / ≠ 0): 8 bins |
| COV-07 | First transaction right after reset release | Touched |

**Code coverage:** target 100% line, branch, toggle.
- Toggle: all 16 bits of `data_out` must change 0↔1.
- Branch: both branches of `if (valid_in)` and the reset branch must be touched.
- Anything not reached must have a written explanation.

## 6. Checking mechanism (scoreboard)

A cycle-accurate model, written **independently of the RTL** from the spec formula, using Python integers (no bit-slicing):

```text
state: (data, valid)           # model of data_out, valid_out
on each rising edge:
    if rst_n = 0:        data = 0;  valid = 0
    else:
        valid = valid_in
        if valid_in:     data = weight_in * act_in     # Python integer, no bit truncation
        # if not valid_in: data holds its value
compare: valid_out is always compared; data_out is compared only when valid_out = 1 (separate soft check when valid_out = 0)
```

To test the model itself: self-check a few hand values (for example −128 × −128 = 16384) and compare with `numpy` over all 65 536 pairs before using it as the reference.

**Sampling convention (to avoid races).** Drive the inputs right after the rising edge; sample the outputs at the end of the cycle, before the next rising edge (matching Section 0.3 of the spec). PE-07 alone changes `rst_n` mid-cycle and checks the outputs a short time afterwards.

## 7. Environment

- A thin SV wrapper for `pe` (the ports are all scalars so it is very simple; assertions are bound here).
- Driver: drives `valid_in`, `weight_in`, `act_in`, `rst_n` (including mid-cycle reset).
- Monitor: records the inputs and outputs each cycle.
- Scoreboard: the model of Section 6.
- The random seed is printed to the log for reproduction.

## 8. Points that are easy to get wrong in the RTL (added after reading `pe.sv`)

These do **not** replace Section 3; they explain why some items have high priority:

1. The signed product depends on both `weight_in` and `act_in` being declared `signed`; if `signed` is later removed by an edit, the result is wrong for negatives. → caught by PE-02.
2. `result` updates only when `valid_in`; if that condition is removed, `data_out` changes constantly. → caught by PE-05 and SVA-04.
3. `valid_out <= valid_in` with no gating; a wrong latency shows in SVA-02. → PE-01, PE-04.
4. `data_out` is assigned directly from the flop `result`; reset must clear `result` and not only `valid_out`. → PE-06, PE-07.

## 9. Testbench quality check (mutation)

Copy `pe.sv` to a temporary directory, insert one deliberate defect at a time, and rerun the test suite. **Every defect shall make at least one test fail.** A defect that is not caught means the test plan has a hole.

| # | Deliberate defect | Item expected to catch it |
| --- | --- | --- |
| M1 | Remove `signed` from `act_in` (unsigned multiplication) | PE-02 |
| M2 | Remove the `if (valid_in)` condition around `result <=` | PE-05, SVA-04 |
| M3 | Delay `valid_out` by 1 more cycle | PE-01, SVA-02 |
| M4 | `valid_out` taken combinationally from `valid_in` (latency 0) | PE-10 (v0.2), SVA-03 |
| M5 | Reset does not clear `result` | PE-06, PE-07 |
| M6 | Turn reset into synchronous | PE-07 |
| M7 | Narrow the result to 15 bits | PE-02 (at ±16384, −16256) |
| M8 | Invert the sign when both operands are negative | PE-02 |

## 10. Open questions and notes

- **Q-PE-01 (handled in v0.2).** REQ-PE-02 states "keeps the old value" inside the requirement itself, so it is treated as a hard requirement. Both benches fail the run when `data_out` does not hold. A slight contradiction remains: the same sentence also says "meaningful only when `valid_out = 1`", i.e. nothing downstream relies on the hold behavior; the spec writer is asked to clarify whether holding is needed (if dropped, M2 becomes a harmless functional defect).
- **Q-PE-02.** The parameter name in `pe.sv` is `DATA_WIDTH`, while the spec (Section 3.1) calls it `ACT_WIDTH`. **Confirmed** with Spec v3.0 and v4.0 (Section 3.1 uses `ACT_WIDTH`). It is only a naming difference that needs to be settled so the documents and the RTL agree.
- **Q-PE-03.** The spec does not state the reaction of `pe` when `rst_n` falls mid-cycle beyond the phrase "asynchronous reset" (Section 0.5) and REQ-PE-03. PE-07 interprets it as the outputs going to 0 immediately.

## 11. Completion criteria for module `pe`

- [x] Every P0 and P1 item in Section 3 has run and passed; PE-09 ran, or the reason for skipping it is stated.
- [x] Exhaustive PE-02 passes 65 536/65 536 pairs.
- [x] Functional coverage COV-01..07 reaches 100%.
- [x] Code coverage line/branch/toggle is 100%, or the missing part is explained.
- [x] All mutations M1..M8 are caught.
- [x] No open bugs remain; the Q-PE-xx questions are answered or noted.

## 12. Traceability REQ → test

| REQ | Test | Assertion | Coverage |
| --- | --- | --- | --- |
| REQ-PE-01 | PE-01, PE-02, PE-03, PE-08 | SVA-01, SVA-02 | COV-01..05 |
| REQ-PE-02 | PE-03, PE-04, PE-05, PE-08, PE-09 | SVA-03, SVA-04, SVA-06 | COV-04, COV-05 |
| REQ-PE-03 | PE-06, PE-07, PE-08, PE-09 | SVA-05, SVA-06 | COV-06, COV-07 |
