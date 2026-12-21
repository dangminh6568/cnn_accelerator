# Sign-off report for module `line_buffer` (v4.0)

| Item | Content |
| --- | --- |
| Module | `line_buffer` (`rtl/line_buffer.sv`, copied verbatim from the project, **not modified**) |
| Spec | CONVX v4.0 Sections 6.4, 2.2, 2.4, 5.5, 0.5; REQ-LBUF-01 … 07; REQ-SYS-01; OI-02, OI-10, OI-12 |
| Test plan | `docs/vplan_line_buffer.md` (v1.0) |
| Date | 2026-12-06 |
| Tools | Icarus 12 + cocotb 2.1 (4-state); Verilator 5.020 (SVA, coverage); Python 3.13 + numpy |
| **Conclusion** | **NOT PASSED for K = 1: a real bug was found, BUG-LBUF-01 (= OI-02), confirmed by simulation.** For K = 3, 5 the module passes within the contract. The trial fix (`rtl_fix/control_fsm_fixed.sv`, adding 1 wait cycle after each `oy` change) passes K = 1, 3, 5 in both environments. The two K = 1 layers of ResNet-8 (run 4 `S2.sc`, run 7 `S3.sc`) give wrong results if unfixed. There are 5 notes for the spec owner (Section 6). |

## 1. Main finding: BUG-LBUF-01 (OI-02) confirmed

Details: `docs/bug_LBUF-01.md`. Summary: `max_row_needed` is a register so `window_ready` lags `oy` by 1 cycle. In the cycle right after `control_fsm` increments `oy`, the old `window_ready` is still 1, the FSM issues the first tap of the new output row, while the row that tap needs (for K = 1 it is exactly the new row) **has not been loaded** because `ready_in = !window_ready` blocked loading during the previous row. `line_buffer` returns the old content of the slot (row `r − 5`, previous-frame data, or X).

| Evidence | Result |
| --- | --- |
| cocotb `lbuf09` (K = 1, stride 1 and 2, SAME and VALID, 32 frames) on the original RTL | **110 wrong taps** (55 when the taps are issued by the bench, 55 by the real `control_fsm`); `unsafe_issue` = 110; every wrong tap is the first tap of a new output row (`ox = 0`, `oy ≥ 1`) |
| Verilator + SVA, `+k1only=1`, original RTL | error at the first tap of `oy = 1` (`IDEAL tap (oy=1 ox=0 …)`); two independent environments give the same conclusion |
| Scope | K = 1 only (all strides, all pads). K = 3, 5: 0 errors (table in Section 2) |
| Classification | The DUT **matches the spec model** (with `max_row_needed` lagging 1 cycle) but **does not match the zero-padded image**: the RTL does exactly what the spec says, the **spec** allows the bug (REQ-LBUF-07 violated) |
| Fix | `rtl_fix/control_fsm_fixed.sv`: add `oy_prev_q` and `oy_settling = (oy_cnt_q != oy_prev_q)` to `s_run_stall`. Cost: 1 cycle each time `oy` changes, ResNet-8 gains exactly 159 cycles (Σ(out_h−1)) on 206 848 (0.08%) |
| Fix verification | cocotb 11 seeds × 10 tests (K = 1, 3, 5) PASS; Verilator + SVA 25 seeds × 300 frames (K = 1, 3, 5) PASS |

Note: the fix lives in `control_fsm` (`line_buffer.sv` is untouched), so the already signed-off `control_fsm` must rerun its test suite before accepting it.

## 2. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS: `ideal_tap` == numpy zero-pad (300 configurations); `LbModel` == ideal when `window_ready` has no lag (K = 1, 3, 5); with the spec lag: K = 3, 5 correct, **K = 1 wrong in 22 configurations** (OI-02 already reproduced at model level) |
| cocotb, original RTL, K = 3, 5 (`K1=0`) | **11/11 seeds: 9/10 tests PASS**, only `lbuf09` (K = 1) FAILS, as expected |
| cocotb, fixed system, K = 1, 3, 5 | **11/11 seeds PASS 10/10**; each seed ≈ 2.4 million ns simulated, ≈ 30 s, ≈ 100 000 taps |
| Verilator + SVA, original RTL, K = 3, 5 | **25/25 seeds PASS** × 300 frames (≈ 1 million taps per seed) |
| Verilator + SVA, fixed system, K = 1, 3, 5 | **25/25 seeds PASS** × 300 frames; no assertion fired |
| Lint / environment | The RTL compiles on both tools. Icarus 12 limitation: it does not propagate the unpacked-array port `rd_data` out of the module (the wrapper reads `dut.rd_data` directly); `control_fsm` needs an Icarus-only copy (enum assigned from `?:`), the RTL is not modified |

**Errors/holes of the bench itself found along the way (not RTL bugs):**
1. The wrapper read the array port `rd_data` as X in Icarus → changed to read the port variable directly.
2. The model drifted after "late"/"glitch" resets because the intervening clock edge was not fed to the model → added an idle step to the model.
3. The bench sprayed garbage `cfg_kernel_size` into the real `control_fsm` (the FSM reads it directly, REQ-FSM-08 forbids changing it while running) → false "wrong tap order" errors; garbage is now sprayed only in unit mode. **Mutation was rerun after fixing this.**
4. One K = 1 frame inside the K = 3, 5 group of the Verilator bench made all 25 seeds fail on the original RTL → K is now controlled by the `+k1` flag.
5. A tap issued right after `frame_start` sees the old `window_ready` (see N-LBUF-02): the bench must obey the "≥ 3 cycles" contract like the real FSM.

## 3. Cross-check against the spec

| REQ | Checked by | Result |
| --- | --- | --- |
| LBUF-01 (raster, one handshake per pixel, H·W pixels) | LBUF-02, 05, 08; tb `accepted ≤ H·W` | Pass. Pixels accepted in the right order, a host up to 3% slow still correct |
| LBUF-02 (row `r` in slot `r mod 5`) | direct check of `row_buf` (cocotb + Verilator) | Pass: every last row of the frame, W up to 256 (address 1279), H up to 256 |
| LBUF-03 (`ready_in = !window_ready`, no pixel accepted when `window_ready = 1`) | `sample()` every cycle; `a_ready`, `a_nowr` | Pass: no combinational path from inputs |
| LBUF-04 (`window_ready` per formula, `written_row = pad_top` after `frame_start`) | cycle-by-cycle against `LbModel` and an independent SV reference | Pass for every K, stride, pad |
| LBUF-05 (pad tap returns 0 on all lanes) | every pad tap (≈ 40 000 per seed); all four sides | Pass |
| LBUF-06 (`rd_en` at T ⇒ `buf_rd_valid` and `rd_data` at T+1; hold when `rd_en = 0`) | every cycle; `a_bv`, `a_hold` | Pass; 8 cin tiles × 64 channels in correct lane order |
| **LBUF-07** (a tap issued when `window_ready = 1` reads only fully written rows) | `unsafe_issue`, compared with `ideal` | **K = 3, 5 pass; K = 1 does NOT pass (BUG-LBUF-01)**; passes after the fix |
| SYS-01 (line_buffer part: tap data bit-exact) | `ideal` compared tap by tap | Same as LBUF-07 |
| Asynchronous reset (spec 0.5) | LBUF-01; tb 3 reset styles mid-frame | Pass: `buf_rd_valid`, pointers, `written_row`, `max_row_needed` return to 0 immediately; `row_buf` and `rd_data` are not reset, as the spec says |

## 4. Coverage

| Type | Result |
| --- | --- |
| Functional (cocotb, C1 … C9) | **100%** (`zz_coverage` requires 100% to pass): 12/12 configurations, 4/4 pad sides, 6/6 slots, 6/6 (K, stride) `oy` changes, 6/6 resets, 5/5 boundary sizes |
| Verilator (6 seeds merged, fixed system) | line **7/7**, branch **16/16**, toggle **216/240**. The remaining 24 bits are **unreachable** within the legal range: `pad_top/left[2]` (≤ 2), `oy[9]`, `ox[8..9]` (≤ 255), `wr_x[8..9]`, `wr_y[3..9]` (≤ 4), `written_row[9]`, `max_row_needed[9..10]` (≤ 258), `oy_scaled[9]`, `in_height/in_width[9]` (> 256 is `cfg_error`) |

## 5. Mutation testing (64 mutants, exactly 1 edit each)

Baseline: system with the OI-02 fix, K = 1, 3, 5 (the original RTL does not pass the K = 1 tests). Two independent modes: full cocotb; Verilator + SVA.

| Group | Mutants | Result |
| --- | --- | --- |
| Configuration latch / `frame_start` | 9 | 9 caught |
| Write path (condition, `wr_x`, `wr_y`, `written_row`, address, data) | 14 | 14 caught |
| Read path: row / column coordinates | 8 | 8 caught |
| Read path: `is_pad`, `phys_row` | 9 | 7 caught, 2 equivalent |
| Read path: lane, tile, pad, `rd_en`, `buf_rd_valid` | 8 | 8 caught |
| `max_row_needed`, `window_ready`, `ready_in`, reset | 16 | 12 caught, 4 equivalent |
| **Total** | **64** | **58 caught in both cocotb and Verilator; 6 survived, all 6 equivalent** |

| Surviving mutant | Justification (equivalent) |
| --- | --- |
| `pad_no_top` (drop `row_idx < 0`), `pad_no_left` (drop `col_idx < 0`) | The comparison `row_idx >= in_height` mixes signed with unsigned and so **switches to unsigned**: a negative value becomes a huge number and is always `>= in_height`, so the `< 0` condition is redundant. Functionally correct but fragile (see N-LBUF-03) |
| `mrn_cond_ge` (`>=` instead of `>`), `mrn_cond_k` (`K` instead of `K − 1`) | They change only the exact-equality boundary, where both branches yield `in_height + pad_top` (the clamp branch and the `oy_scaled + K` branch give the same value), so `max_row_needed` is unchanged |
| `oys_ne1` (`stride != 1` instead of `== 2`) | `stride` takes only 1 or 2 when `cfg_error = 0` |
| `rst_wrow` (reset `written_row` = 5) | Overwritten at `frame_start` before use; before that `window_ready = 1` in both cases (mrn = 0), so it is unobservable |

**No mutant was caught only by internal checks; 0 bench holes.** Mutation was run twice: the first run exposed bench errors (Section 2, item 3); after fixing, cocotb ran fully again with the same result (58 caught, 6 equivalent).

## 6. Notes and questions for the spec owner

| ID | Content | Proposal |
| --- | --- | --- |
| **BUG-LBUF-01 / OI-02** | Confirms the K = 1 bug (Section 1). Spec Section 6.4 itself describes the 1-cycle lag, so REQ-LBUF-07 contradicts the description | Accept the fix in `control_fsm` or another approach; update REQ-LBUF-07 to "satisfied" and rerun the `control_fsm` bench |
| N-LBUF-01 | `rd_data` has no reset: after reset it is X (4-state) until the first read | Accept (meaningful only when `buf_rd_valid = 1`); state it in Section 6.4 |
| N-LBUF-02 | Right after `frame_start`, `window_ready` is still computed from the old configuration for 1 to 2 cycles (it may be 1). This is safe only because `control_fsm` must pass `S_LOAD_WEIGHT`, `S_LOAD_BIAS` (≥ 3 cycles) before `S_RUN` | Write it as a contract; check by assertion in `conv_accel_top` |
| N-LBUF-03 | `is_pad` relies on an implicit signed → unsigned conversion (the two `< 0` conditions are redundant). Correct but fragile if someone makes `in_height` signed | Write it explicitly (`$unsigned` or drop the redundant condition); `-Wall` lint will flag it |
| N-LBUF-04 | `frame_start` in the same cycle as `valid_in`: the RTL prioritises `frame_start` and drops the pixel even though `ready_in` may be 1 (the handshake looks accepted). **Not checked** (outside the contract) | `conv_accel_top` shall not issue `in_valid` in the `frame_start` cycle; check once the top exists (together with Q-SKIP-03) |
| OI-10 | Only the default configuration was checked (`K_MAX = 5`, `MAX_DIM = 256`) | Keep as recorded |

## 7. Lessons (for DV learners)

1. **Two reference levels.** A "per spec" model matches the RTL but is wrong in the same way as the spec; only by adding an independent "ideal" answer (zero-padded image) does the bug appear. A bench that compares only against a model rewriting the RTL logic would report PASS for this bug.
2. **The bug appears only in a narrow combination**: K = 1 and only the first tap of a new row. A bench with only K = 3, 5 passes 100%, coverage 100%. You must list the "suspicious cases" from the spec (OI-02) and aim straight at them.
3. **Data must differ.** If rows have identical pixels, stale data equals the correct data and the bug is masked; random 512-bit pixels make the collision probability zero.
4. **Plug in the real module.** The same bug is seen when taps are driven by the bench and when issued by the real `control_fsm`; the latter proves the bug is not a bench artefact.
5. **Run mutation after the bench is clean.** A bench error (garbage configuration into the FSM) can kill mutants spuriously; first confirm the baseline passes, then trust the results.
6. **Tell equivalent mutants apart by reasoning** (`row_idx < 0` redundant through type conversion), not by ignoring them.

## 8. Limitations (not checked at module level)

- Throughput/OI-12 (non-overlapped row loading): only noted, cost not measured.
- `frame_start` coinciding with `valid_in` (N-LBUF-04); a tap issued < 3 cycles after `frame_start`.
- Non-default parameters (OI-10); timing; area.
- The fix was tested only with this `line_buffer`; the `control_fsm`'s own bench has not been rerun.

## 9. Completion criteria

- [x] Golden model self-test passes (including reproducing OI-02 at model level).
- [x] Original RTL: K = 3, 5 pass 11 cocotb seeds and 25 Verilator seeds; K = 1 fails with root-cause analysis (110 taps, mechanism, fix).
- [x] Fix: K = 1, 3, 5 pass 11 cocotb seeds and 25 Verilator seeds.
- [x] Functional 100%; line, branch 100%; toggle 216/240, the remaining 24 bits unreachable (justified).
- [x] Mutation: 58/64 caught in both modes; 6 survivors all equivalent with justification; 0 bench holes.
- [ ] **Open**: the spec owner approves the BUG-LBUF-01 fix and reruns the `control_fsm` bench.

## 10. How to rerun

```bash
cd <extracted directory>
scripts/run_lbuf.sh                 # self-test, 11 cocotb seeds (original + fixed), 25 Verilator seeds (original + fixed), ≈ 25 minutes
JOBS=2 python3 mutation/mutate_lbuf.py all all    # 64 mutants × 2 modes (≈ 1 hour with 2 processes)
python3 scripts/covsum.py line_buffer.sv cov_*.dat # summarise Verilator coverage
```
Requirements: Python 3.13, numpy, cocotb 2.1, Icarus 12, Verilator 5.020. Environment variables: `SEED`, `N_RAND`, `K1=1` (add K = 1), `FIX=1` (the bench yields 1 cycle like the fixed FSM), `FSMRTL=` (path to `control_fsm`), `NOMEM=1`.

## 11. File list

`rtl/line_buffer.sv`, `rtl/control_fsm.sv`, `rtl_fix/control_fsm_fixed.sv` · `model/lbuf_model.py`, `model/test_lbuf_model.py` · `tb/line_buffer/{Makefile,lbuf_wrap.sv,test_lbuf.py,sv/tb_lbuf.sv,sv/main_cov.cpp}` · `mutation/mutate_lbuf.py` · `scripts/run_lbuf.sh`, `scripts/covsum.py` · `docs/vplan_line_buffer.md`, `docs/signoff_line_buffer.md`, `docs/bug_LBUF-01.md`
