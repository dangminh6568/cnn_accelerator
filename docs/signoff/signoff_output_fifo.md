# Sign-off report for module `output_fifo` (v4.0)

| Item | Content |
| --- | --- |
| Module | `output_fifo` (`rtl/output_fifo.sv`, RTL in the project, **not modified**; copied verbatim from `output_fifo.sv`) |
| Spec | CONVX v4.0 (Draft) Sections 6.10, 5.2, 5.5, 0.5; REQ-OFIFO-01 … 06; REQ-SYS-09; OI-07, OI-08 |
| Test plan | `docs/vplan_output_fifo.md` (v1.0) |
| Date | 2026-12-06 |
| Tools | Icarus 12 + cocotb 2.1 (4-state); Verilator 5.020 (SVA, coverage); Python 3.13 |
| **Conclusion** | **PASSED within the contract in vplan Section 1, default parameters. No functional bug found in the RTL.** **OI-07 measured for the first time: the safety margin of `almost_full` is exactly 0** (the FIFO reaches exactly 16/16 in every trial, no overflow; adding **one** pipeline stage causes overflow). There are 5 notes for the spec owner (Section 6). |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS: queue == array + circular-pointer model over 400 000 cycles; signed lane `pack/unpack` |
| cocotb (Icarus), 10 tests | **11/11 seeds PASS 10/10**; each seed ≈ 395 000 ns simulated, ≈ 3 s; 0 soft warnings |
| Port-only mode (cocotb) | PASS 10/10 (seed 1) |
| Verilator + SVA (unit) | **25/25 seeds PASS** × 100 000 cycles: ≈ 31 000 writes, ≈ 25 000 reads, ≈ 33 000 rejected writes, ≈ 250 resets (3 styles), ≈ 260 `soft_reset`, ≈ 43 000 full cycles, ≈ 1 700 `wr_ptr` wrap-arounds; no assertion fired |
| **Integration `control_fsm` + `output_fifo` (OFIFO-S)** | **25/25 seeds PASS × 300 layers = 7 500 layers**, 1 136 078 output words in correct order, 305 038 FIFO-full cycles, **3 268 1-tap-group layers, 815 of them reaching exactly `count = 16`**; `overflow` = 0 and no write ever into a full FIFO; `done` always arrives after all results are in the FIFO; tap count correct |
| Lint | The original RTL is **rejected by both Icarus 12 and Verilator 5.020** because `fifo_mem <= '0` assigns a whole array (see N-OFIFO-01). Simulation uses a copy with a `for` loop instead; the RTL is not modified |

The two unit environments use two independently written references (Python deque; SV queue) and reach the same conclusion.

**FAILs / bench holes found along the way (none are RTL bugs).**
1. Icarus and Verilator cannot compile the original RTL (whole-array assignment): the Makefile and script generate a simulation-only copy.
2. A concurrent SVA with `errs++` in the `else` block made Verilator report an Internal Error → only `$error` remains; the `$stable` assertion was wrong with a short reset pulse between two edges → added the `rst_hit` flag.
3. **Mutation exposed a bench hole:** `soft_no_mem` and `rst_no_mem` (reset/soft_reset not clearing the 16 memory cells) survived in both full cocotb and Verilator, because the bench did not compare memory contents after `soft_reset`. Added: cocotb scans the 16 cells after each `soft_reset`; the SV bench checks the 16 cells after `soft_reset` and right after asynchronous reset. Both mutants are now caught.
4. The integration bench hung in the "wait for FIFO empty" loop when a mutant made `ofifo_empty` permanently 0 → added a timeout and an error report instead of hanging.

## 2. Cross-check against the spec

| REQ / clause | Checked by | Result |
| --- | --- | --- |
| OFIFO-01 (write when `valid_in ∧ count < 16`; full ⇒ reject even with a read, set sticky `overflow`) | OFIFO-02, 03, 07, 08; SVA-O1 | Pass: writes at every `count` 0 … 15; rejected at 16 with/without a read; a rejected word does not enter the order; `overflow` persists even through empty |
| OFIFO-02 (`valid_out = count ≠ 0`; `data_out` is the oldest word; in-order) | OFIFO-01, 06, 08; SVA-O2 | Pass: 7 500 integrated layers + ≈ 1 million words in order; each lane independent (signed) |
| OFIFO-03 (`count` +1 on write only, −1 on read only, hold on both/neither) | OFIFO-02; SVA-O3 | Pass at every `count`; no bypass when empty (write + `ready_out` at `count = 0` ⇒ `count = 1`, no read) |
| OFIFO-04 (`almost_full = (count ≥ 7)`) | OFIFO-01; SVA-O4 | Pass at all 17 values of `count`, both directions 6↔7; mutants with threshold 6/8/`>7`/`==7`/full-only are all caught |
| OFIFO-05 (`ofifo_empty = count = 0`) | OFIFO-01; SVA-O5 | Pass |
| OFIFO-06 (`soft_reset` clears pointers, contents, `count`, `overflow`; takes priority over a same-cycle write) | OFIFO-03, 04; SVA-O6 | Pass: 17 `count` × 4 contexts × overflow 0/1; a same-cycle write is dropped; `soft_reset` + rejected write does **not** set overflow; the 16 cells equal 0 (internal check) |
| Asynchronous reset (spec 0.5) | OFIFO-05; SVA-O6 | Pass: 3 styles (before edge, after edge, short pulse with no clock edge) × `count` {0, middle, 16}; cleared instantly |
| REQ-SYS-09 (`overflow = 0` in valid operation) | OFIFO-S | **Pass, but the margin is 0** (Section 5) |
| No combinational path input → output | Every cycle (cocotb) | Pass: every output depends only on registers |

## 3. Coverage

| Type | Result |
| --- | --- |
| Functional (cocotb, C1 … C10) | **100%** at every seed 1 … 11 (`zz_coverage` requires 100% to pass) |
| Line / branch / toggle (Verilator, 10 seeds merged, on the `for`-loop copy) | **3/3, 14/14, 216/216** |

## 4. Mutation testing (70 mutants, exactly 1 edit each)

Four modes: (1) full cocotb (internal checks), (2) port-only cocotb, (3) unit Verilator + SVA, (4) Verilator integrated with the real `control_fsm`.

| Classification | Count | Notes |
| --- | --- | --- |
| Caught in **all three unit modes** | **66** | Write/read conditions (7), pointers/addresses (11), lanes (4), `count` (6), `overflow` (6), `soft_reset` (10), reset (5), flags/thresholds/parameters (17) |
| Caught with internal checks, **not** at ports | 2 | `soft_no_mem`, `rst_no_mem`: do not clear the 16 cells on `soft_reset`/reset. At the ports, `data_out` when empty is undefined (spec), so it cannot be observed; only the **soft** check "`data_out = 0` right after reset" exists. Caught by the memory-cell scan (cocotb) and the cell check (SV) |
| Survived, **structurally equivalent** | 1 | `ovf_on_any_rej`: `valid_in ∧ ¬wr_en ∧ count ≠ 0` ≡ `valid_in ∧ count = 16` (verified mutant) |
| Survived, **equivalent within the contract** | 1 | `data_out_reg`: `data_out = 0` when empty (stricter than the RTL, valid because the spec leaves it undefined) |
| Survived, **bench hole** | **0** | |

**68/68 non-equivalent mutants are caught by the full suite; 66/68 are caught at the ports.** Integration mode (4) catches 40 mutants, including every threshold mutant that raises the overflow risk (`almost_full` at 8, `> 7`, `== 7`, full-only, inverted polarity; `PIPE_DELAY_TOTAL = 8`): exactly the faults the unit bench sees only at flag-value level, while the integration bench sees the consequence (FIFO overflow).

## 5. OI-07: sensitivity of the `almost_full` margin (main finding)

Conditions: real `control_fsm`; datapath replaced by a delay line so the FIFO's `valid_in` arrives at T+9 relative to the tap issue (spec 5.2); `ready_out = 0` long enough to fill the FIFO; layer with 1-tap groups (K=1, cin=1, cout=1: one result per cycle).

| Tap → FIFO delay | Result |
| --- | --- |
| **9 cycles (spec)** | `max count` = **16 = `OFIFO_DEPTH`**; `overflow` = 0; 815 1-tap layers reach exactly 16 |
| 10 cycles (one extra stage) | **Overflow**: write into a full FIFO, `overflow` = 1 |
| 8 cycles | `max count` = 15 (1 spare) |

Explanation (matches the hand calculation): `almost_full` rises when `count ≥ 7` and becomes visible after the 7th tap has entered the FIFO (10 cycles after the first tap); at that moment exactly 9 results are still in flight, so 7 + 9 = 16. Conclusion: **OI-07 is not a bug, but the safety margin is zero**. The spec already says "just enough, no spare" (OI-07) and OI-14 (if the 3-input adder is split, `PIPE_DELAY_TOTAL` = 10); **combining the two, one added pipeline stage will cause overflow and data loss with no warning other than the `ofifo_overflow` flag** (debug, not yet wired to a port).

## 6. Notes and questions for the spec owner

| ID | Content | Proposal |
| --- | --- | --- |
| N-OFIFO-01 | **RTL portability**: `fifo_mem <= '0;` (whole-array assignment) is rejected by Icarus 12 and Verilator 5.020. Commercial tools accept it, but free-tool users cannot compile | Replace with `for (int i = 0; i < OFIFO_DEPTH; i++) fifo_mem[i] <= '0;` (this bench has proven them equivalent) |
| N-OFIFO-02 | `OFIFO-07/OI-07`: the `almost_full` margin is 0 (Section 5); `ofifo_overflow` is only a debug flag | Consider `almost_full` at `OFIFO_DEPTH − PIPE_DELAY_TOTAL − 1` (= 6, one spare entry) or `OFIFO_DEPTH = 32`; keep the assertion `ofifo_overflow = 0` in every system test |
| N-OFIFO-03 | Reset and `soft_reset` clear all 16 × 64 memory bits (`fifo_mem <= '0`): this forces synthesis into 1 024 flops with reset instead of a small RAM, costing area; the spec requiring only `count`/pointers to be cleared is enough for a correct FIFO (contents are unobservable) | Decide from synthesis data (OI-18); if the content clear is dropped, REQ-OFIFO-06 must change the words "clears contents" |
| N-OFIFO-04 | `data_out` when empty is the old word (undefined); if `post_processing`/a later stage samples `data_out` without using `valid_out`, it may read garbage | State it in spec 6.10; currently only `valid_out` says the data is meaningful |
| OI-08 | 4-bit pointers and 5-bit `count` are hard-coded: correct only for `OFIFO_DEPTH = 16`; the bench checks only this configuration | Keep as recorded; if the depth changes use `$clog2` and rerun the bench |

## 7. Lessons (for DV learners)

1. **Checking a status flag ≠ checking the consequence.** The unit bench checks `almost_full = (count ≥ 7)` exactly, but only by plugging in the real `control_fsm` do we learn whether that threshold is enough (margin zero). Joining two real modules with a substitute delay line is a cheap way to check a cross-module property before `conv_accel_top` exists.
2. **Measure sensitivity instead of just "pass".** Changing one delay parameter (`DLY`) showed the margin is 0, information absent from a "pass 100%" report.
3. **Mutation checks the bench too.** `soft_no_mem` and `rst_no_mem` survived because the bench did not compare memory contents; 100% coverage does not reveal this.
4. **Distinguish "unobservable at the ports" from "bench missing".** `data_out` when empty is undefined, so clearing the contents can only be checked by internal observation; state the reason instead of forcing a port-level check.
5. **Benches must also guard against hangs.** A wait loop on `ofifo_empty` without a timeout hung the bench on a mutant; every wait loop needs a limit.

## 8. Limitations (not checked at module level)

- The real datapath at T+9 (only a substitute delay line was used); connecting `output_fifo` with `post_processing` and `out_*` at the top (OI-01).
- Non-default parameters (OI-08); timing/area (OI-18).
- Behaviour when `ready_out` is X while the FIFO is not empty (outside the contract).

## 9. Completion criteria

- [x] Golden model self-test passes.
- [x] Every test passes ≥ 10 cocotb seeds (11) and ≥ 20 Verilator seeds (25 unit + 25 integration); no assertion fired.
- [x] Functional 100%; line, branch, toggle 100% (on the `for`-loop copy).
- [x] Every non-equivalent mutant caught (68/68); the 2 survivors are justified; 0 bench holes.
- [x] OI-07 measured; every REQ-OFIFO-01 … 06 cross-checked; ambiguities recorded in Section 6.

## 10. How to rerun

```bash
cd <extracted directory>
scripts/run_ofifo.sh            # 11 cocotb seeds (≈ 35 s) + PORT_ONLY + 25 Verilator seeds + 25 integration seeds
python3 mutation/mutate_ofifo.py all all    # 70 mutants × 4 modes (≈ 25 minutes with 3 parallel processes)
# measure OI-07 sensitivity: compile tb_sys.sv with -GDLY=5 => expect "write into full FIFO"
```
Requirements: Python 3.13, cocotb 2.1, Icarus 12, Verilator 5.020. Environment variables: `SEED`, `N_RAND`, `PORT_ONLY=1`, `FAST=1`.

## 11. File list

`rtl/output_fifo.sv` · `model/fifo_model.py`, `model/test_fifo_model.py` · `tb/output_fifo/{Makefile,output_fifo_wrap.sv,test_ofifo.py,sv/tb_ofifo.sv,sv/tb_sys.sv,sv/main_cov.cpp}` · `sva/ofifo_sva.sv` · `mutation/mutate_ofifo.py` · `scripts/run_ofifo.sh` · `docs/vplan_output_fifo.md`, `docs/signoff_output_fifo.md`
