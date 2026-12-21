# Verification plan `line_buffer` (CONVX v4.0)

| Item | Content |
| --- | --- |
| Module | `line_buffer` (`rtl/line_buffer.sv`, RTL in the project, **not modified**) |
| Spec | CONVX v4.0 Sections 6.4, 2.2, 2.4, 5.5, 0.5; REQ-LBUF-01 … 07; REQ-SYS-01; OI-02, OI-10, OI-12 |
| Plan version | v1.0, 2026-12-06 |
| Environment | (A) Icarus 12 + cocotb 2.1 (4-state): `line_buffer` + REAL `control_fsm` in the same wrapper; taps driven from the bench (unit) or from the FSM (sys). (B) Verilator 5.020 + SVA (2-state): real `line_buffer` + `control_fsm`, separate SV reference. Two independent references (Python and SV). |
| Verified configuration | Default parameters (`K_MAX = 5`, `MAX_DIM = 256`, `MAX_CIN = 64`, 512-bit pixel). Other parameters are **not** verified (OI-10). |

## 1. Scope and contract

**In scope:** accepting raster pixels through `valid_in ∧ ready_in`; storage by slot `r mod 5`; `written_row`/`window_ready`/`ready_in` (including the 1-cycle lag of `max_row_needed`); tap read (`rd_en` → `buf_rd_valid`, `rd_data` after 1 cycle, held when `rd_en = 0`); `cin_tile` selection (8 lanes out of 64 channels); zero-padding on all four sides; stride 1 and 2; K = 1, 3, 5; SAME and VALID; configuration latched at `frame_start`; asynchronous reset.

**Contract (assumptions, stated explicitly):**
- `frame_start` is a 1-cycle pulse with no `valid_in` in the same cycle; pixels are supplied only after `frame_start`.
- Taps are issued only by `control_fsm`, at least 3 cycles after `frame_start` (the FSM must pass through `S_LOAD_WEIGHT`, `S_LOAD_BIAS`); `oy, ox, ky, kx` follow the loop order of Section 2.2; `cfg_kernel_size` stays constant during a run (REQ-FSM-08).
- The configuration is valid per Section 1.1 (`cfg_error = 0`; VALID has H, W ≥ K); `pad_top`, `pad_left` follow the formula of Section 6.1.
- `data_in` may be X when `valid_in = 0`.
- The contents of `row_buf` are **not** reset; reading an unwritten cell is undefined (this is exactly the criterion of REQ-LBUF-07).

**Out of scope:** `MAX_DIM` that is not a power of 2, `K_MAX ≠ 5` (OI-10); timing; channels `≥ in_channels` being 0 (the host's job, REQ-SYS-10).

## 2. Verification architecture

| Component | Role |
| --- | --- |
| `model/lbuf_model.py` | **Two layers**: (1) `ideal_tap`: the element of the zero-padded image (checked with numpy in the self-test), with **no** notion of slots/row counters; (2) `LbModel`: a cycle-accurate model following the spec as written (slot `r mod 5`, `written_row`, `max_row_needed` as a register lagging by 1 cycle). `LbModel` matches RTL ⇔ RTL follows the spec; `ideal` matches `LbModel` ⇔ the spec is correct (REQ-LBUF-07). |
| `tb/line_buffer/test_lbuf.py` + `lbuf_wrap.sv` | Every cycle: compare `window_ready`, `ready_in`, `buf_rd_valid`, `rd_data` with `LbModel` (SPEC) and, for each tap, compare the data with `ideal` (IDEAL); checks there is no combinational path from the inputs to `window_ready`/`ready_in`; checks the slot layout through the internal `row_buf`; statistics on "tap issued while the row was not yet written" (`unsafe_issue`); functional coverage. The wrapper flattens `data_in`/`rd_data` and connects the real `control_fsm` (`sel_fsm`). |
| `tb/line_buffer/sv/tb_lbuf.sv` | Independent SV reference (self-computed configuration, `written_row` = `pad_top + ⌊accepted/W⌋`, `max_row_needed` as a register) + SVA (`a_ready`, `a_bv`, `a_hold`, `a_nowr`); random frames, 3 reset styles mid-frame, boundary sizes (W = 256, H = 256, ox ≥ 128). |
| `mutation/mutate_lbuf.py` | 64 mutants, each altering exactly 1 place, two modes: full cocotb and Verilator + SVA. |

**Naming convention for K = 1:** because OI-02 makes the original RTL fail the K = 1 tests, K = 1 appears only in `lbuf09` and when `K1=1`/`+k1=1` is set. The regression runs three configurations: original RTL K = 3, 5 (must PASS), original RTL K = 1 (must FAIL = confirms the bug), and the fixed system (`rtl_fix/control_fsm_fixed.sv`) K = 1, 3, 5 (must PASS).

## 3. Test list (cocotb)

| ID | Goal | REQ |
| --- | --- | --- |
| LBUF-01 | After reset; 1 frame K = 3 SAME; 3 reset styles (idle and mid-frame) | 04, 06, spec 0.5 |
| LBUF-02 | Sweep K × stride × pad × size (SAME 1…8, VALID ≥ K), nci 1…8, unit and sys | 01 … 07 |
| LBUF-03 | Every `cin_tile` 0…7 (512-bit pixel, channels 32 … 63 carry data) | 06 |
| LBUF-04 | Boundaries: W = 256 (address 1279), H = 256 (`written_row` 258), H = 1, W = 1, SAME with an image smaller than K | 01, 02, 05 |
| LBUF-05 | Slow host / slow taps / maximum rate; `ofifo_almost_full` interjected into the real FSM | 03, 04 |
| LBUF-06 | Junk `cfg_*` after `frame_start`; `frame_start` mid-frame (abandon the partial frame, different configuration) | 04 |
| LBUF-07 | `data_in = X` when `valid_in = 0` | 01 |
| LBUF-08 | Constrained random (unit and real FSM) | all |
| LBUF-09 | **OI-02**: K = 1, stride 1/2, SAME/VALID, many rows, unit and real FSM | 07 |

## 4. Assertions and checks (Verilator)

`a_ready` (`ready_in == !window_ready`); `a_bv` (`buf_rd_valid == $past(rd_en)`); `a_hold` (`rd_data` held when `rd_en = 0`); `a_nowr` (no pixel accepted when `window_ready = 1`); in the tb: `window_ready` == `pad_top + ⌊accepted/W⌋ ≥ max_row_needed_ref`, every tap == the zero-padded image, tap count = `out_h·out_w·nco·K²·nci`, `row_buf` in the right slot, `accepted ≤ H·W`.

## 5. Functional coverage (cocotb, target 100%)

C1 configuration (K × stride × pad: 12); C2 number of cin tiles (1, 2, 3–7, 8); C3 padding on all four sides; C4 slot read (5) and wrap-around (> 5 rows); C5 `oy` change by (K, stride) (6); C6 pacing (slow host, slow taps, maximum, FIFO stall); C7 3 reset styles × (idle, mid-frame); C8 size boundaries; C9 others (X, restart, junk cfg, `nco > 1`, real FSM). Code coverage (Verilator): line, branch, toggle (bits that cannot be reached because of the stated size limits are justified).

## 6. Completion criteria

- [ ] The golden model self-check passes (including reproducing OI-02 at model level).
- [ ] Original RTL: K = 3, 5 pass with ≥ 10 cocotb seeds and ≥ 20 Verilator seeds; K = 1 fails with a root-cause analysis.
- [ ] Fixed version: K = 1, 3, 5 pass with the same number of seeds.
- [ ] Functional coverage 100%; line and branch 100%; toggle: only unreachable bits remain.
- [ ] Every non-equivalent mutant is caught; survivors must be justified.
