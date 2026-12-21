# BUG-LBUF-01 (= OI-02): `line_buffer` / `control_fsm` read a row not yet loaded at the first tap of a new output row when K = 1

| Item | Content |
| --- | --- |
| Severity | **High**: wrong results within the supported scope; two K = 1 layers of ResNet-8 (run 4 `S2.sc`, run 7 `S3.sc`) are affected |
| Module | `line_buffer.sv` (register `max_row_needed`), found at the interface with `control_fsm.sv` (`s_run_stall`) |
| Violates | REQ-LBUF-07 (a tap issued while `window_ready = 1` shall read only rows that are fully written), REQ-SYS-01 |
| Status | **Confirmed by simulation** (previously only a suspicion reasoned from the code). Occurs only with **K = 1** (stride 1 and 2, VALID and SAME); K = 3, 5 are safe (see the Scope section) |
| Found by | `lbuf09_oi02_k1` (cocotb, both bench-issued taps and the real `control_fsm`), `tb_lbuf +k1only=1` (Verilator); the Python model also reproduces it at spec level (`test_lbuf_model.py`) |

## Mechanism (confirmed by waveforms and data)
`max_row_needed` is a register, so it lags `oy` by 1 cycle. In the cycle right after `control_fsm` increments `oy`, `window_ready` is still computed from the old `oy` (still 1), so the FSM does not stall and issues the first tap `(ky = 0, kx = 0, cin = 0)` of the new output row. `ready_in = !window_ready` has blocked loading new rows for the whole time the previous row was being processed, so the row this tap needs **has not been written**: `line_buffer` returns the old content of the slot (row `r − 5` of this frame, or data of the previous frame, or X in 4-state simulation).

With K = 1, stride 1: when `oy` changes from `k−1` to `k`, `written_row = k` (only rows 0 … k−1 are present), while the first tap needs row `k`. The pixel `ox = 0` of every output row from `oy = 1` on is wrong (only the first tap, since later taps are already stalled by the new `window_ready`).

## Simulation figures
- cocotb (`lbuf09`, seed 1, 32 K = 1 frames, 1 842 taps with data): **110 wrong taps** (55 when the taps are issued by the bench, 55 when issued by the real `control_fsm`); all 110 are the first tap of a new output row; `unsafe_issue = 110` (reads of unloaded rows).
- Values read: X (rows 1 … 4 of the first frame, Icarus), or data of row `r − 5` (row 5 onward), or stale data of the previous frame; the DUT **matches the spec model** (the model has max_row_needed lagging by 1 cycle), i.e. the RTL does exactly what the spec says, and **the spec itself** allows the bug.
- Verilator + SVA: `tb_lbuf +k1only=1` stops at the first error (`IDEAL tap (oy=1 ox=0 …)`).

## Scope
| K | stride | Result | Reason |
| --- | --- | --- | --- |
| 1 | 1, 2 | **WRONG** | the first tap needs exactly the new row |
| 3, 5 | 1, 2 | correct (SAME and VALID, rows 1 … 256, W up to 256) | `ky = 0` reads a row already in the previous window |

Proof of the scope via the model (`test_lbuf_model.py`): K = 3, 5 are correct with a lagging `window_ready`; K = 1 is wrong in 22 configurations tried.

## Verified fix (`rtl_fix/control_fsm_fixed.sv`, `line_buffer.sv` untouched)
```systemverilog
logic [DIM_W-1:0] oy_prev_q;
always_ff @(posedge clk or negedge rst_n) if (!rst_n) oy_prev_q <= '0; else oy_prev_q <= oy_cnt_q;
logic oy_settling;  assign oy_settling = (oy_cnt_q != oy_prev_q);
assign s_run_stall = (at_group_boundary && ofifo_almost_full) || (!window_ready) || oy_settling;
```
Adds exactly 1 wait cycle each time `oy` changes (comparing two local registers, creating no combinational path from `line_buffer`). Value: ResNet-8 gains exactly `Σ (out_h − 1) = 159` cycles (measured in fsm11) on 206 848 (0.08%).
Result: cocotb 11 seeds × 10 tests (K = 1, 3, 5) PASS; Verilator + SVA 25 seeds × 300 frames PASS; K = 1 errors gone.

Two other approaches (spec Section 9): compute `max_row_needed` from the next `oy` (needs an extra path from the FSM), or make `window_ready` combinational from `oy` (loses the benefit of cutting the critical path). The approach above lives in `control_fsm`; if `control_fsm` must stay untouched, gating `window_ready` with an "`oy` just changed" flag inside `line_buffer` also works, but then `window_ready` depends combinationally on `oy` (tried functionally, not chosen for timing reasons).

## Why it is hard to see
- Only the **first** tap of a row and only when K = 1: a bench using only K = 3 or 5 passes completely.
- The spec-based model does **not** report the error: you must compare against an independent "ideal" answer (zero-padded image), not just the cycle model.
- If the image has identical pixels across rows, the stale data equals the correct data and the bug is masked.
