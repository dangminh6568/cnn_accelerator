# Sign-off report for module `skip_mem` (v4.0)

| Item | Content |
| --- | --- |
| Module | `skip_mem` (`rtl/skip_mem.sv`, RTL in the project, **not modified**; copied verbatim from `claude/skip_mem.sv`) |
| Spec | CONVX v4.0 (Draft) Sections 6.12, 2.2, 2.4, 0.5, 5.4; REQ-SKIP-01 … 06; DR-04 |
| Test plan | `docs/vplan_skip_mem.md` (v1.0) |
| Date | 2026-12-03 |
| Tools | Icarus 12 + cocotb 2.1 (4-state); Verilator 5.020 (SVA, coverage); Python 3.13 |
| **Conclusion** | **PASSED within the input contract in vplan Section 1, default parameter configuration. No bug found in the RTL.** There are 3 questions/notes for the spec owner (Section 8), none blocking sign-off. |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS: register model == spec model ("the k-th read returns the k-th loaded word") over 300 sequences, 54 744 reads; example group order `(oy, ox, cout_tile)` |
| cocotb (Icarus), 14 tests | **11/11 seeds PASS 14/14**; each seed ≈ 167 800 cycles, 92 500 writes, 58 000 reads; 0 soft warnings |
| Port-only mode (cocotb) | PASS 14/14 (seed 1) |
| Verilator + SVA | **25/25 seeds PASS** × 100 000 cycles: 1 671 402 writes, 711 838 reads, 704 resets (2 styles), 2 802 `frame_start`, 730 writes at address 2047, 164 reads at 2047, 1 849 reads after `rd_ptr` wrapped, 2.5 million cycle-by-cycle comparisons, 600 full scans of all 2048 cells, 0 assertions fired, 0 soft-check violations |

The two environments use two independently written references (Python; SV with a "loaded" flag) and reach the same conclusion.

**One FAIL during the runs (not an RTL bug).** Seed 8 in the first run was flagged by `zz_coverage` for missing the bin `C8_reset_ctx = (early, ptr0, rd_idle)`: the reset was "read idle" but test SKIP-09 had just read in the cycle immediately before (`rd_valid` still 1). This is a directed-test hole in the bench (depending on the random read count = 0). Added 1 idle cycle before reset in the "idle" branch and reran all 11 seeds: 14/14.

## 2. Cross-check against the spec

| REQ / clause | Checked by | Result |
| --- | --- | --- |
| SKIP-01 (`ready_in` = 1; write at the right `wr_ptr`, increment, return to 0 after `last_in`) | SKIP-01, 02, 03, 08, 11, SVA-S1/S5/S8 | Pass: the pointer goes through 0 … 2047, 20 different load lengths (1 … 2048), every cell receives the right word, garbage `last_in` when `valid = 0` does not clear the pointer |
| SKIP-02 (`frame_start` sets **both** `wr_ptr` and `rd_ptr` to 0) | SKIP-04, SVA-S11 | Pass: 8 `wr_ptr` positions × 7 `rd_ptr` positions; contents not cleared |
| SKIP-03 (`load_done` combinational) | SKIP-02, SVA-S3 | Pass |
| SKIP-04 (read delayed by 1; `rd_ptr` increments only on `rd_en`) | SKIP-05, 11, SVA-S4/S6/S7/S10 | Pass: single reads, bursts, gaps of 1 … 5 cycles; a gap does **not** skip a word |
| SKIP-05 (lane `j` at bit `[8j +: 8]`) | SKIP-07, 08 | Pass (8 lanes, negative bytes, one lane at a time) |
| SKIP-06 (the g-th read returns the g-th loaded word) | SKIP-01, 06, 12 | Pass: checked by **load order** (the word loaded at position g), not by recomputation; ResNet-8 runs 3/6/9 (2048 / 1024 / 512 words) and 3 small layers |
| Spec 0.5: control flops reset asynchronously; the memory array is not reset | SKIP-09 (3 reset styles), SKIP-10, SVA-S9 | Pass: `rd_valid`, `wr_ptr`, `rd_ptr` return to 0 at once; unloaded cells are X on Icarus; contents survive reset |
| Behaviour: "hold when `rd_en = 0`" | soft check | Pass; see Q-SKIP-01 |

## 3. Coverage

- **Functional (cocotb, 100% at every seed):** C1 7/7; C3 5/5; C4 2048/2048; C5 2048/2048; C6 6/6; C7 (`frame_start` at `wr_ptr`) 3/3 and (at `rd_ptr`) 3/3; C8 8/8; C9 3/3; C10 1/1; C11 2/2; C12 3/3; C13 1/1.
- **Code (Verilator, `skip_mem.sv` alone, seed 1):** line 6/6, branch 10/10, toggle 224/224 (the `mem` array has no toggle coverage in Verilator; memory contents are checked by direct comparison).
- **Reset contexts in the Verilator bench** are not the tool for closing coverage: each seed covers only part of the 8 contexts (0 … 4 contexts missing per seed); the full reset matrix is in cocotb SKIP-09 (C8 8/8, C13 1/1).

## 4. Mutation (46 mutants)

| Group | Result |
| --- | --- |
| Every non-equivalent mutant except the groups below | **40/40 caught in all three modes** (full cocotb, port-only cocotb, Verilator) |
| `depth_2047` | Caught by cocotb (both modes); in Verilator it is caught at compile time (array size mismatch with the SVA ports), not by data comparison |
| Caught only by the soft check | `rd_no_hold` (`rd_skip` does not hold when `rd_en = 0`), `rst_rddata_none` (reset does not clear `rd_skip`): see Q-SKIP-01 |
| Survived, **equivalent within the contract** | `ptr_prio_swap` (swap the priority of `valid_in`/`frame_start` on `wr_ptr`), `rptr_prio_swap` (swap the priority of `rd_en`/`frame_start` on `rd_ptr`), `rd_bypass_write` (the read sees data being written), `write_blocked_in_reset` (block writes during reset): differ only in situations the contract excludes (SKIP-13 describes them) |

**Mutation score: 40/42 non-equivalent mutants caught by hard checks; 42/42 counting soft checks; 4 equivalent within the contract.**

The read-pointer group (9 `rptr_*` mutants, plus `rst_rdptr_none` and `rd_uses_wrptr`/`rd_addr_*`) is the most valuable part for this module, because `rd_ptr` is the only place where `skip_mem` differs from `weight_mem`: `rd_ptr` not cleared by `frame_start`, reset to 1, not incrementing, incrementing every cycle, incrementing on write, step of 2, wrapping at 1024, cleared by `last_in`, not reset: **every non-equivalent mutant of this group is caught in port-only mode** (no need to look at the inner level), by comparing every word read with the word loaded at position g. Only `rptr_prio_swap` is equivalent within the contract.

## 5. What the RTL does that the spec does not state (SKIP-13, descriptive, not bugs)

| # | Situation | Observed behaviour |
| --- | --- | --- |
| a | `frame_start` in the same cycle as `valid_in` | The word is written to the **old** address of `wr_ptr` (e.g. ptr = 3: into address 3), then `wr_ptr` returns to 0 |
| b | `frame_start` in the same cycle as `rd_en` (`rd_ptr` = 5) | `rd_skip` receives the word at the **old** address (5), then `rd_ptr` returns to 0: `frame_start` wins over `rd_en` on the pointer but the data is still read |
| c | Read and write to the same address in the same cycle | `rd_skip` receives the **old** value; the cell receives the new value |
| d | Write (`valid_in`) during reset | The data still enters `mem[0]` (the write block has no reset), `wr_ptr` stays 0 |
| e | Reading beyond the number of words loaded in this layer | Returns the **old word from the previous layer** (or X if never written); no error flag |
| f | 2050 consecutive reads | The 11-bit `rd_ptr` wraps to 0 at 2048 (the 2049th read returns word 0 again); no overflow flag |
| g | Loading 2050 words without `last_in` | `wr_ptr` wraps, words 2049, 2050 **overwrite** addresses 0, 1; no error flag |

## 6. Lessons

- **Same bench template, different weak point:** `skip_mem` is like `weight_mem` on the write side but different on the read side. The trap is not in the data but in the **two independent pointers** (one write, one read) and in `frame_start` clearing both. The test targets exactly this: SKIP-04 runs a grid (`wr_ptr` × `rd_ptr`) at 8 × 7 positions then checks the first three reads.
- **Check by order, not by formula:** when there is no address formula (only "the k-th read"), the independent expectation is *the word loaded at position k*, and every loaded word is globally unique (`unique_words`), so a read from a wrong address always shows up.
- **Directed holes that depend on randomness:** seed 8 exposed an idle-reset bin that depended on the random read count. A bin that must be hit needs a directed path independent of the seed.
- **Also check the "stale leftover" behaviour:** old words from the previous layer remain in `mem`; if the top wires `rd_en` wrongly (e.g. reading when `skip_en = 0`), the consequence is reading the previous layer by mistake with no error reported (SKIP-13e).

## 7. Limitations (stated plainly)

1. **The same author** wrote the golden model, the SVA and read the spec; two independent models and checking by load order reduce but do not eliminate the risk of a shared misunderstanding.
2. Mutation is 46 hand-written faults, not an automatic tool.
3. Verilator is 2-state: X/Z is checked only on Icarus (SKIP-10).
4. **Only default parameters were checked** (`COUT_TILE = 8`, `ACT_WIDTH = 8`, `SKIP_DEPTH = 2048`). The wrapper and bench are fixed accordingly.
5. Formal has not been run. A feasible property: "the k-th read after `frame_start` returns the k-th loaded word" on a shrunken model (`SKIP_DEPTH = 16`).
6. The bench reads the inner level through hierarchical references (`dut.wr_ptr`, `dut.rd_ptr`, `dut.mem`); if renamed, the wrapper/SVA fail to compile (a loud failure, not a silent one).
7. **Integration not checked**: the AND gate `bias_rd_en ∧ cfg_skip_en` at the top (Table 7.2 #38; `conv_accel_top` still has no RTL at OI-01), `rd_valid` against `acc_out_valid` (#39), `frame_start` wired to `skip_mem` (#41), a missed `load_done` pulse (OI-06 extended to the skip flow, OI-17). These belong to `control_fsm` and `conv_accel_top`.

## 8. Open questions

| ID | Content | Status |
| --- | --- | --- |
| Q-SKIP-01 | Spec Section 6.12 says "`rd_skip` holds when `rd_en = 0`" in the Behaviour part (prose); REQ-SKIP-04 mentions only `rd_valid` and `rd_ptr`; nothing says `rd_skip` after reset. The RTL holds the value and clears it to 0 on reset. Two mutants (`rd_no_hold`, `rst_rddata_none`) are caught only by the soft check. **The spec owner needs to decide**: promote it to a REQ or declare it don't-care. Same kind as Q-BMEM-01, Q-WMEM-01, Q-POST-01, Q-ACC-01. | Open |
| Q-SKIP-02 | **There is no overflow check on either side** (OI-17): loading > 2048 words without `last_in` overwrites address 0, 1 … (SKIP-13g); reading > 2048 times wraps `rd_ptr` (SKIP-13f); reading beyond the loaded words returns the old word of the previous layer (SKIP-13e). Moreover `cfg_error` (REQ-CFG-06) **has no condition** `out_h × out_w × num_cout_tiles ≤ SKIP_DEPTH` when `skip_en = 1`; with `in_height = in_width = 256` the host can easily exceed it. Safe if the host obeys REQ-SYS-13. **Needs confirmation** when verifying `cfg_reg_block` whether that error condition should be added. | Open, moved to `cfg_reg_block` |
| Q-SKIP-03 | **`skip_mem` does not know `skip_en`.** The protection "when `skip_en = 0` it shall not be read" (REQ-SYS-14, Table 7.2 #38) lives entirely in the AND gate of the top, which has no RTL yet. Without that gate, `rd_ptr` still increments in a layer that does not use skip, but `frame_start` clears it in the next layer, so the consequence shows only when `skip_en = 1` and `frame_start` arrives **after** the first read (outside the contract). It needs a test at `conv_accel_top` with a layer sequence alternating `skip_en` 0/1. | Open, moved to `conv_accel_top` |

## 9. Completion criteria

- [x] Golden model self-test passes.
- [x] 14 tests pass 11 cocotb seeds; 25 Verilator seeds; no assertion fired.
- [x] Functional, line, branch, toggle coverage 100%.
- [x] Mutation 40/42 hard-caught, 2 caught only softly (Q-SKIP-01), 4 equivalent within the contract with justification.
- [x] Every REQ-SKIP-01 … 06 and spec 0.5 cross-checked.
- [ ] Q-SKIP-01 needs a spec-owner decision; Q-SKIP-02 waits for `cfg_reg_block`; Q-SKIP-03 waits for `conv_accel_top`.

## 10. How to rerun

```bash
scripts/run_skip.sh 11 25                 # self-test + 11 cocotb seeds + 25 Verilator seeds
cd tb/skip_mem && SEED=1 N_RAND=30000 make          # one cocotb seed
SEED=1 PORT_ONLY=1 make                              # port-only
python3 mutation/mutate_skip.py all       # 46 mutants, writes build/muts/results.json
RTL=/path/to/skip_mem.sv make                        # run on a different RTL
```

Requirements: Icarus 12, Verilator 5.020, `pip install cocotb numpy`. The Verilator build uses `-O0` (≈ 20 s). To get `coverage.dat` use `--cc --exe --build` with `tb/skip_mem/sv/main_cov.cpp` (`--binary` does not write a coverage file).

## 11. File list

`rtl/skip_mem.sv` · `model/skip_model.py`, `model/test_skip_model.py` · `tb/skip_mem/{Makefile, skip_mem_wrap.sv, test_skip.py}` · `tb/skip_mem/sv/{tb_skip.sv, main_cov.cpp}` · `sva/skip_sva.sv` · `mutation/mutate_skip.py` · `scripts/run_skip.sh` · `docs/vplan_skip_mem.md`, `docs/signoff_skip_mem.md`
