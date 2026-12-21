# Verification plan `output_fifo` (CONVX v4.0)

| Item | Content |
| --- | --- |
| Module | `output_fifo` (`rtl/output_fifo.sv`, RTL in the project, **not modified**) |
| Spec | CONVX v4.0 Sections 6.10, 5.2, 5.5, 0.5, 4.4; REQ-OFIFO-01 … 06; REQ-SYS-09; OI-07, OI-08 |
| Plan version | v1.0, 2026-12-06 |
| Environment | (A) Icarus 12 + cocotb 2.1, 4-state. (B) Verilator 5.020 + SVA, 2-state. (C) Verilator: REAL `control_fsm` + REAL `output_fifo` + a 9-cycle delay line replacing the datapath (checks OI-07). Two independently written reference models. |
| Verified configuration | Default parameters (`QUANT_OUT = 8`, `COUT_TILE = 8`, `OFIFO_DEPTH = 16`, `PIPE_DELAY_TOTAL = 9`). Other parameters are **not** verified (hard-coded 4-bit pointers, OI-08). |

## 1. Scope and input contract

**In scope:** write when `valid_in ∧ count < 16`; reject a write when full (even if a read occurs in the same cycle) and set `ofifo_overflow` (sticky); show-ahead read (`data_out` = oldest word, combinational from the pointer, independent of the inputs); `valid_out = (count ≠ 0)`; `ofifo_empty`; `ofifo_almost_full = (count ≥ 7)`; no bypass when empty; synchronous `soft_reset` (clears pointers, `count`, contents, `overflow`; takes priority over write/read); asynchronous reset; lane layout (lane `j` at bits `[8j +: 8]`, signed); no combinational input-to-output path.

**Contract (assumptions, stated explicitly):**
- `valid_in` and `soft_reset` are not X outside reset; `data_in` is X only when `valid_in = 0`; `ready_out` is X only when the FIFO is empty.
- Writing while full and `soft_reset` at any time are **valid** (spec 6.10 defines the behavior), so they are fully verified at module level. `REQ-SYS-09` (overflow = 0 in valid operation) is a **system-level** property, verified in the integration bench (Section 2, OFIFO-S).
- Reset is released on the falling clk edge (REQ-SYS-04); it may be asserted at any time, including a short pulse with no clock edge.
- `data_out` when the FIFO is empty is **undefined** (it may be a stale word); only a soft check that it equals 0 right after reset/`soft_reset`.

**Out of scope:** non-default parameters; timing; the real datapath in front (only the substitute delay line is used).

## 2. Verification architecture

| Component | Role |
| --- | --- |
| `model/fifo_model.py` | Pure queue model (deque) with **no** circular pointers. `test_fifo_model.py`: compared with an array + circular pointer model written differently over 400 000 cycles. |
| `tb/output_fifo/test_ofifo.py` + `output_fifo_wrap.sv` | Per-cycle scoreboard (`valid_out`, `empty`, `almost_full`, `overflow`, `data_out` when data is present); checks the **internals** (`count`, `wr_ptr`, `rd_ptr`, the word just written lands in the right cell, all 16 cells equal 0 after reset/`soft_reset`); checks there is no combinational input-to-output path; functional coverage. The wrapper flattens the `data_in` port (unpacked array). |
| `sva/ofifo_sva.sv` + `tb/.../sv/tb_ofifo.sv` | Separate SV reference (SV `queue`), compared every cycle; SVA concurrently; random bench with 8 density modes, 3 reset styles, sparse `soft_reset`. |
| `tb/.../sv/tb_sys.sv` (**OFIFO-S**) | Real `control_fsm` + real `output_fifo` + delay line: `last_in_acc` (T+5) is delayed by 4 more stages to become `valid_in` (T+9, spec 5.2). Random layers biased toward 1-tap groups (K=1, cin=1: the worst case of OI-07); `ready_out` held low for up to 200 cycles and then released; random `window_ready`. Checks: `overflow = 0`, no write into a full FIFO, output order/data, `done` ⇒ all results are already in the FIFO (system-level REQ-FSM-06), tap count. A `DLY` parameter is used to measure sensitivity. |
| `mutation/mutate_ofifo.py` | 70 mutants, each altering exactly 1 place; four modes: full cocotb, cocotb port-only view, unit Verilator, integration Verilator. |

## 3. Test list (cocotb)

| ID | Goal | REQ |
| --- | --- | --- |
| OFIFO-01 | Fill/drain repeatedly, order, `almost_full` at 6/7/8, `empty`, pointers wrapping many times, holding count at 5/6/7/8 | 02, 03, 04, 05 |
| OFIFO-02 | Write + read in the same cycle at every `count` 0 … 16 (no bypass when empty; write rejected when full) | 01, 03 |
| OFIFO-03 | Write when full: rejected (even with a read in the same cycle), `overflow` sticky, data/order not corrupted, cleared by `soft_reset`/reset; `soft_reset` in the same cycle as a rejected write does **not** set overflow | 01, 06 |
| OFIFO-04 | `soft_reset` at `count` 0 … 16 × {none, write, read, both} × overflow 0/1; usable immediately afterwards; contents equal 0 | 06 |
| OFIFO-05 | Asynchronous reset, 3 styles × `count` {0, mid, 16}; a write during reset has no effect; X | spec 0.5 |
| OFIFO-06 | Independent lanes: ±127/−128, −1, walking-1/0 across 64 bits | 02 |
| OFIFO-07 | Load patterns: `ready_out` low > 20 cycles, `valid_in` low > 20 cycles, 8 write/read density pairs | 01, 03 |
| OFIFO-08 | Constrained random, 6 density phases, random reset and `soft_reset`, contract X | all |
| OFIFO-09 | **Describes** `data_out` when empty (not a requirement) | recorded |

## 4. Assertions (SVA, Verilator)

| ID | Content |
| --- | --- |
| SVA-O1 | `overflow` == reference; sticky; cleared only by `soft_reset`/reset |
| SVA-O2 | `valid_out` == (count ≠ 0); `data_out` == oldest word when data is present |
| SVA-O3 | `count` == reference, ≤ 16; `wr_ptr`, `rd_ptr` == reference |
| SVA-O4 | `almost_full` == (count ≥ 7) |
| SVA-O5 | `ofifo_empty` == (count = 0) |
| SVA-O6 | `soft_reset` ⇒ one cycle later `count = 0`, `overflow = 0`, empty, all 16 memory cells equal 0; asynchronous reset clears immediately (including a short pulse) |

## 5. Functional coverage (cocotb, target 100%)

C1 write/read/both at each `count`, rejection at 16 (with/without read), no bypass when empty; C2 `almost_full` at each `count` (17) and both transition directions 6↔7; C3 pointer wrap (4); C4 `soft_reset` by `count` (17) × context (5) × overflow (2); C5 reset 3 styles × `count` {0, mid, 16} (9); C6 data classes (6); C7 each lane reaches −128 and 127 (16); C8 overflow lifecycle (5); C9 X (3); C10 load patterns (4). Code coverage (Verilator): line, branch, toggle.

## 6. Mutation

70 mutants (see `mutation/mutate_ofifo.py`): write/read conditions (7); pointers and memory address (11); lane layout (4); `count` (6); `overflow` (6); `soft_reset` (11); reset (7); status flags and thresholds of `almost_full`/`empty`/`valid_out`, the `PIPE_DELAY_TOTAL` parameter (18). Survivors are classified as equivalent within the contract/structure (with justification) or as bench gaps.

## 7. Completion criteria

- [ ] The golden model self-check passes.
- [ ] Every test passes with ≥ 10 cocotb seeds and ≥ 20 Verilator seeds (unit and integration); no assertion fires.
- [ ] Functional, line, branch and toggle coverage are 100%.
- [ ] Every non-equivalent mutant is caught; any caught only by a soft check is recorded as a question for the spec owner.
- [ ] OI-07 has measured data (sensitivity to pipeline latency); each REQ-OFIFO is cross-checked; ambiguities are recorded in the sign-off report.
