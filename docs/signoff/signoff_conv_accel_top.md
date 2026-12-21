# Sign-off report for `conv_accel_top` (system level, v4.0)

| Item | Content |
| --- | --- |
| DUT | `conv_accel_top.sv` (copied verbatim from the project, **not modified**) + 12 RTL modules; `accumulator_bank` has BUG-ACC-01 fixed (exactly as the file in the project) |
| Spec | CONVX v4.0 Sections 7, 5, 2, 4; REQ-SYS-01 … 15; Table 7.2 #1 – #41; OI-01, 02, 06, 07, 17; N-LBUF-04; Q-SKIP-03 |
| Test plan | `docs/vplan_conv_accel_top.md` |
| Date | 2026-12-07 |
| Tools | cocotb 2.1 + **Verilator 5.48** (2-state); Python 3.13 + numpy. Icarus 12 cannot be used for the top (Section 6, N-TOP-01) |
| **Conclusion** | **The wiring of `conv_accel_top` PASSES: all 41 rows of Table 7.2 are correct, no wiring bug found.** The system is **bit-exact against the golden model** over the whole supported scope **when using the `control_fsm` with the OI-02 fix** (15/15 tests × 5 seeds; ResNet-8 all 9 runs, 206 848 taps, 217 778 cycles). **With the original `control_fsm`, the system is WRONG on every multi-row K = 1 layer** (OI-02 confirmed at system level): the two K = 1 runs of ResNet-8 are wrong by 15 words (run 4) and 7 words (run 7). Mutation on the top: 66/71 caught; the 5 survivors are all equivalent (with justification). |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden self-test (`test_top_model.py`) | PASS: 72 random layers == nested loops written directly from Sections 2.2/4.2; ResNet-8 = 206 848 taps |
| `FIX=1` (fixed control_fsm), 5 seeds × 15 tests | **75/75 PASS**; each seed ≈ 3.5 – 4 million ns, ≈ 45 s; K = 1: 0/972 wrong words |
| `FIX=0` (original control_fsm), 5 seeds × 15 tests | 75/75 PASS **as expected** (the OI-02 test confirms the bug): K = 1 wrong **63 – 71 / 972 words** per seed; K = 3, 5 entirely correct |
| ResNet-8 9 runs (`RESNET=1`), `FIX=1` | **9/9 bit-exact**; 206 848 taps (matches table 1.4.2); **217 778 cycles** (+5.3% over ideal, including weight/bias/skip loading and waiting for row loading) |
| ResNet-8 9 runs, `FIX=0` | run 4 wrong by 15 words, run 7 wrong by 7 words, the other 7 runs correct; 217 619 cycles. The difference from `FIX=1` is **exactly 159 cycles** = Σ(out_h − 1), matching the figure for the fix |
| Functional coverage (14 groups, 87 bins) | **100%** (`zz_coverage` mandatory); with `FIX=0` the multi-row K = 1 bins (known wrong) are excluded |
| Mutation of `conv_accel_top.sv` | 71 mutants: **66 caught**, 5 survived, all 5 equivalent (Section 4) |

## 2. Cross-check against requirements

| REQ / item | Checked by | Result |
| --- | --- | --- |
| REQ-SYS-01 (bit-exact), 02 (order, count) | TOP-01, 03, 03b, 03c, 04, 11; word-by-word against golden | **Pass** with `FIX=1`; **NOT passed with `FIX=0` when K = 1** (OI-02) |
| REQ-SYS-04 (reset), REQ-POST-06 | TOP-07: early/late reset at random times mid-layer, 12 times × 4 seeds | Pass: everything returns to 0, next layer correct |
| REQ-SYS-09 (`ofifo_overflow` = 0), OI-07 | TOP-05 + invariant I3 in **every** test | **Pass, but the margin is zero**: the FIFO reaches 16/16 with 1-tap groups (K = 1, Cin ≤ 8) and blocking `out_ready`; no overflow ever |
| REQ-SYS-10 (spare lanes), 13 (skip size), 14 (skip garbage) | TOP-03b (64 tile combinations), TOP-06, TOP-06b (1 156 and 2 048 words) | Pass |
| REQ-SYS-11 (Table 7.2 wiring, especially #6, #30, #39, #29, #38) | 71-mutant mutation + invariants I1 – I8 | Pass (Section 4) |
| REQ-SYS-12 (parameter consistency) | parameter mutants `PIPE_DELAY_*`, `SKIP_DEPTH`, `MAX_CIN/COUT`, `K_MAX` | Pass (Section 4) |
| REQ-SYS-15 (v3.0 compatibility) | **Not checked directly** (no v3.0 RTL); the golden formula with `skip_en = relu_bypass = 0`, Cin, Cout ≤ 32 coincides with v3.0 and is covered by the sweeps | Partial |
| REQ-SYS-05, 06, 08 (host contract) | Bench complies; no test violates it at top level | Out of scope (OI-03, 04, 06) |
| REQ-CFG-06, 03 (configuration errors) | TOP-08: 11 error conditions; `error` = 1, START ignored | Pass |

## 3. Open questions closed

| Item | Conclusion |
| --- | --- |
| **OI-01** (top has no RTL / not compiled) | **Closed**: the file compiles on Verilator 5.48 (lint shows only width warnings from the submodules) and works correctly. Only the note "not compiled" at the top of the file needs updating |
| **OI-02** at system level | **Confirmed**: data is wrong at the first tap of a new output row when K = 1 (≈ 7% of words of the K = 1 layers tried; 15/512 words in run 4). **The fix in `control_fsm` was also verified at system level**: 0 errors, ResNet-8 correct |
| **OI-07** at system level | `almost_full` = `count ≥ 7` is **exactly just enough**: FIFO peak = 16/16 with 1-tap groups, no overflow (see Section 5). The safety margin is **zero**, same conclusion as `output_fifo` |
| **Q-SKIP-03** (AND gate #38) | **Closed**: the top has the gate; the mutant removing the gate (`s_gate_missing`) and the one turning it into OR are caught by invariant I2 (`skip_mem` read while `skip_en = 0`) and by wrong data in a skip layer after a non-skip layer |
| `rd_valid == acc_out_valid` (#30, #39) | Checked every cycle in every test (I1, I2): always true |
| **N-LBUF-04** (`frame_start` together with `valid_in`) | **Cannot happen in practice**: in the START cycle `in_ready` is always 0 (after reset, after layer completion, after layer abort: 5/5 scenarios × 4 seeds), so a pixel is never "accepted then dropped". No extra protection is needed at the top, but it should be written into the host contract |
| **OI-17** (skip) | Does not hang when `skip_en = 1` with fully loaded skip (including exactly `SKIP_DEPTH` = 2 048 words); partial or no skip loading is **not checked** (outside the contract, see OI-06) |

## 4. Mutation (71 mutants, exactly 1 edit each; baseline `FIX=1`)

| Group | Mutants | Caught |
| --- | --- | --- |
| State gating, `busy_in`/`done_in` | 5 | 5 |
| `control_fsm` ports (cfg, `window_ready`, `almost_full`, `*_load_done`, `frame_start`) | 9 | 9 |
| `weight_mem`, `bias_mem`, `skip_mem` (including AND gate #38, `last`, `frame_start`, `rd_en`, `rd_base`) | 19 | 18 (`b_fs_0` equivalent) |
| `line_buffer` (cfg, `oy/ox`, `ky/kx`, `cin_tile_cnt`, `rd_en`, `valid_in`) | 11 | 11 |
| `pea_valid_in` (AND), `pe_valid_in`, `tree_valid_in`, `first/last`, source of `acc_valid_in` | 11 | 8 (3 equivalent) |
| `post_processing` (`skip_en/shift`, `relu_bypass`, `requant_shift`, `bias_in`) | 8 | 8 |
| `output_fifo` (`soft_reset`, `ready_out`, `valid_in`) | 3 | 3 |
| Parameters (`PIPE_DELAY_TREE/TOTAL`, `SKIP_DEPTH`, `MAX_CIN/COUT`, `K_MAX`) | 8 | 8 |
| Tool check (no-op) | 1 | 0 (as expected) |
| **Total** | **71** | **66; 5 survived** |

| Survivor | Justification (equivalent) |
| --- | --- |
| `b_fs_0` (`bias_mem` does not receive `frame_start`) | `wr_ptr` returns to 0 by itself after `bload_last`; `frame_start` only matters when bias loading is abandoned midway, which happens only on reset (which clears `wr_ptr`). Equivalent within the host contract |
| `pea_valid_buf`, `pea_valid_or` | `buf_rd_valid` and `w_rd_valid` are always equal (both are `tap_rd_en` delayed by 1 cycle; invariant I4 checks this every cycle), so AND, OR and a single branch give the same result. The AND is redundant defensive logic, as the note of Table 7.2 #24 says |
| `post_valid_bias` (`acc_valid_in` taken from `bias_mem.rd_valid`) | `b_rd_valid == acc_out_valid` (I1 checks every cycle), equivalent; but it **violates Table 7.2 #29** ("solely from `acc_out_valid`") so it is a maintenance risk and not a functional bug |
| `pea_act_weight_swap_none` | Control no-op mutant, survives as expected |

Two points to state plainly:
- `par_total10` (`PIPE_DELAY_TOTAL` = 10 at the top) is caught only by coverage (the FIFO no longer reaches 16/16), the data is still correct: it is effectively **a valid fix for OI-07** (lowering the `almost_full` threshold to 6). The bench does not treat it as a functional bug.
- Mutation was run after the baseline was clean; `par_skipdepth1024` initially **survived**, exposing a bench hole (no skip test above 1 024 words) → TOP-06b was added → it is now caught.

## 5. System-level findings (no new RTL bug)

1. **OI-02 confirmed independently at system level** (found by: top data against golden, not relying on the `line_buffer` model). Two K = 1 layers of ResNet-8 are broken if unfixed.
2. **The OI-07 margin is exactly 0 in the real system.** Measured FIFO peaks (1-tap group, blocking `out_ready`): K = 1, Cin ≤ 8, Cout = 8 and 64 all reach 16/16, 0 overflows. Every longer configuration (K = 3, 5) reaches only 4 – 8/16. ResNet-8 never hits the bad case (shortest group is 2 taps).
3. **Not all pixels are accepted**: `ready_in = !window_ready`, so the rows after the last needed row are not accepted until `oy_cnt` exceeds `out_h` (after the last tap). Harmless, but **the host shall not treat "received all H × W pixels" as the layer-completion condition**. The number of accepted pixels ∈ [needed rows × W, H × W].
4. **Measured performance cost**: ResNet-8 217 778 cycles = 206 848 taps + 10 930 cycles (5.3%): including loading 1 210 weight words, bias, skip, row loading (OI-12) and the 159 cycles of the OI-02 fix.

## 6. Notes / questions for the spec owner

| ID | Content | Proposal |
| --- | --- | --- |
| N-TOP-01 | Icarus 12 does not propagate unpacked-array ports between instances (rd_data is correct inside `line_buffer`, X at `pe_array`). Simulating the top with Icarus gives wrong results silently | Use Verilator ≥ 5.0 for the top; note in the README. This is a tool limitation |
| N-TOP-02 | The first line of `conv_accel_top.sv` says "not compiled / simulated" | Update after this sign-off |
| N-TOP-03 | `pea_valid_in = buf_rd_valid & w_rd_valid`: redundant (the two flags are always equal) | Keep (defensive), or remove to save one gate; invariant I4 already protects it |
| N-TOP-04 | Host contract: accepted pixel count ≠ H×W (Section 5.3); START only after the previous layer is `DONE`; `in_valid` in the START cycle is harmless but should be avoided | Write into Section 7.3 |
| N-TOP-05 | REQ-SYS-15 not checked directly (no v3.0 RTL/vectors) | If the v3.0 testbench is kept, rerun it on the v4.0 RTL as in Appendix C.3 |
| OI-02, OI-07 | Keep the proposals in `bug_LBUF-01.md`, `signoff_output_fifo.md` | The spec owner decides on the OI-02 fix (a verified fix exists) and the `almost_full` margin |

## 7. Lessons (for DV learners)

1. **Check the environment before suspecting the RTL.** The X at the top is not an RTL bug but an Icarus limitation. How to tell: compare signals **inside a submodule** with the **net at the top** (`u_lbuf.rd_data` correct, `u_pea.act_in` X). Two independent tools are a powerful debugging aid.
2. **The bench's own mistakes** show up when it really runs: (a) the assumption "all H×W pixels are accepted" is wrong; (b) the `out_ready` pattern waiting for `almost_full` locks itself on the last words; (c) with `out_ready = 0` forever the layer never finishes (correct by design). Every bench error must be understood before being fixed, not relaxed away.
3. **Mutation on the top only needs wire edits**, but it measures what coverage cannot: all four surviving mutants lead to a design remark (redundant gate, the "solely" convention, redundant `frame_start`).
4. **A surviving mutant may be a bench hole** (`SKIP_DEPTH`): each must be examined, never assumed "equivalent".
5. **Run the bench in two modes** (original / fixed RTL): the original mode *must* fail exactly where predicted, otherwise the bench does not really see the bug.

## 8. Limitations

- 2-state simulation (Verilator): X checking at the top is meaningless; X was checked in the individual modules with Icarus.
- ResNet-8 data is random, not real weights (OI-16); CIFAR-10 accuracy not measured.
- Host-contract violations (OI-03, 04, 06) and partial skip loading (OI-17) are only noted, with no tests.
- Timing and area not checked (OI-18); non-default parameters only through parameter mutants.
- Only one seed for the full ResNet-8 (70 s each).

## 9. Completion criteria

- [x] Golden model self-test passes.
- [x] `FIX=1`: 5 seeds × 15 tests PASS; ResNet-8 9 runs bit-exact.
- [x] `FIX=0`: OI-02 reproduced at system level (63 – 71 wrong words per seed; runs 4 and 7).
- [x] Functional coverage 100%.
- [x] Mutation: 66/71 caught; 5 survivors justified.
- [ ] **Open**: the spec owner approves the OI-02 fix and decides the OI-07 margin; update the "not compiled" note in the top.

## 10. How to rerun

```bash
source scripts/env_vl548.sh      # Verilator 5.48 for cocotb (pip install verilator, fix -include in verilated.mk, wrap --version)
scripts/run_top.sh 5             # self-test, 5 seeds FIX=1 and FIX=0, ResNet-8 9 runs (≈ 15 minutes)
JOBS=2 python3 mutation/mutate_top.py     # 71 mutants (≈ 35 minutes)
```
Bench environment variables: `FIX` (1 = fixed control_fsm), `SEED`, `N_LAYERS`, `RESNET` (1 = 9 runs), `TOP` (path to `conv_accel_top.sv` or a mutant).

## 11. File list

`rtl_top/*.sv` (12 modules + top + `control_fsm_orig/fixed.sv`) · `model/top_model.py`, `model/test_top_model.py` · `tb/top/{Makefile,test_top.py}` · `mutation/mutate_top.py` · `scripts/run_top.sh`, `scripts/env_vl548.sh` · `docs/vplan_conv_accel_top.md`, `docs/signoff_conv_accel_top.md`
