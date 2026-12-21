# Verification plan `bias_mem` (CONVX v4.0)

| Item | Content |
| --- | --- |
| Module | `bias_mem` (`rtl/bias_mem.sv`, RTL in the project, **not modified**) |
| Spec | CONVX v4.0 Sections 6.3, 0.5, 2.4, 5.4, 7.3; REQ-BMEM-01 … 04 |
| Plan version | v1.0, 2026-12-02 |
| Environment | (A) Icarus 12 + cocotb 2.1, 4-state. (B) Verilator 5.020 + SVA, 2-state. Two independently written reference models. |
| Verified configuration | Default parameters (`MAX_COUT = 64`, `COUT_TILE = 8`, `ACC_WIDTH = 32`). Other parameter values are **not** verified. |

## 1. Scope and input contract

**In scope:** sequential loading of 1 INT32 per cycle (`ready_in`, write pointer, `last_in`, `load_done`), `frame_start` returns the pointer to 0 without clearing contents, reading 8 adjacent biases at `rd_base` with 1-cycle latency, `rd_valid`, data held when `rd_en = 0`, asynchronous reset, independence from data in unused cycles.

**Contract (assumptions, stated explicitly):**
- One load is ≤ 64 words and ends with `last_in`.
- No `frame_start` in the same cycle as `valid_in` (spec 7.3 step 7: bias is loaded after `START`).
- No read (`rd_en`) in the same cycle as a write (`valid_in`): the FSM reads the bias after loading is finished.
- No loading during reset.
- `rd_base ∈ [0, 56]`. In practice `control_fsm` issues only multiples of 8 (Section 6.3); the tests still sweep every value 0..56 because REQ-BMEM-04 states the general formula `bias_reg[rd_base + i]`.
- Reset is released on the falling clk edge (REQ-SYS-04); it may be asserted at any time, including a short pulse with no clock edge.

**Out of scope:** connection to `control_fsm` / `post_processing` / `conv_accel_top` (system level); non-default parameters; behavior outside the contract (only **described** in BMEM-13, not a requirement).

## 2. Verification architecture

| Component | Role |
| --- | --- |
| `model/bias_model.py` | Cycle-accurate register-level model; `None` = unknown memory cell (spec 0.5). `test_bias_model.py` compares it with a **spec-level** model (list + pointer, no register simulation) on 300 random sequences. |
| `tb/bias_mem/test_bias.py` | Per-cycle scoreboard; checks the **internals** (`wr_ptr`, all 64 `bias_reg` cells every cycle, including the check that "an unloaded cell must not be written"); checks combinational `ready_in`, `load_done`; checks there is no combinational input-to-output path; checks immediate reset; functional coverage. The model is synchronized with the real memory contents at the start of each test. |
| `sva/bias_sva.sv` + `tb/.../sv/tb_bias.sv` | Separate SV reference (array + "loaded" flags + pointer), compared every cycle; SVA concurrently; constrained-random bench, two reset styles (before the rising edge / short pulse after the rising edge). |
| `mutation/mutate_bias.py` | 33 mutants, each altering exactly 1 place; run in three modes: full cocotb, cocotb port-only view, Verilator. |

## 3. Test list (cocotb)

| ID | Goal | REQ |
| --- | --- | --- |
| BMEM-01 | Each address holds a unique value; read all 8 tiles (single, consecutive, reverse); read **before** loading (unknown cell) | 01, 04 |
| BMEM-02/03 | `ready_in` always 1; `load_done` = `valid ∧ last` for every combination, with random `rd_en`/`rd_base` | 01, 03 |
| BMEM-04 | Load of n = 1..64 from `last_in`, the next load starts at 0; a junk `last_in` when `valid = 0` does not return the pointer to 0 | 01 |
| BMEM-05 | `frame_start` at **every** pointer position 0..63, contents not cleared; combined with reads | 02 |
| BMEM-06 | Single reads, bursts, reads with gaps; `rd_valid` delayed by 1; data held when `rd_en = 0` | 04 |
| BMEM-07 | Sweep `rd_base` over all values 0..56 (including non-multiples of 8) | 04 |
| BMEM-08 | Walking-1/0 and extremes for every bit of every address | 01, 04 |
| BMEM-09 | Reset: {before, after the rising edge, **short pulse with no clock edge**} × pointer {0, mid} × read {idle, busy}; reloading after reset starts at 0 | spec 0.5, 02 |
| BMEM-10 | X/Z: reset while all inputs are X; `data`/`last`/`rd_base` are X in unused cycles | spec 0.5 |
| BMEM-11 | Constrained random, with write/read/`frame_start`/reset density varying by phase | all |
| BMEM-12 | Realistic layer sequence (Cout = 64, 20, 16, 8, 24, …, 1, 3, 17), loading full tiles or only `out_channels` values | spec 7.3 |
| BMEM-13 | **Describes** behavior outside the contract (the bench checks are disabled): (a) `frame_start` in the same cycle as a write; (b) read and write to the same address in the same cycle; (c) write during reset; (d) `rd_base` 57..63; (e) lanes not loaded in a later layer | recorded |

## 4. Assertions (SVA, Verilator)

| ID | Content |
| --- | --- |
| SVA-B1 | `ready_in` is always 1 |
| SVA-B2 | `wr_ptr` equals the reference pointer every cycle |
| SVA-B3 | `load_done = valid_in ∧ last_in` |
| SVA-B4 | `rd_valid` equals the reference; SVA-B8: `rd_valid == $past(rd_en)` (enabled only after ≥ 1 clean edge since reset) |
| SVA-B5 | `rd_bias` is correct when `rd_valid`, for any lane the reference marks "known" |
| SVA-B6 | Every known `bias_reg` cell equals the reference |
| SVA-B7 | Asynchronous reset clears `rd_valid`, `wr_ptr` immediately |
| SVA-B9 | `frame_start` ⇒ `wr_ptr = 0` one cycle later |
| Soft | `rd_bias` holds its value when `rd_valid = 0`; goes to 0 after reset (the spec only says this in prose, see Q-BMEM-01) |

## 5. Functional coverage (cocotb, target 100%)

C1 load length {1, 2-7, 8, 9-23, 24, 25-63, 64} (7); C2 `rd_base` {0, 8, …, 56, unaligned} (9); C3 data class {min, −1, 0, 1, max, negative, positive} (7); C4 each address written (64); C5 each address read (64); C6 read run/gap patterns (6); C7 `frame_start` at pointer {0, mid, 63} (3); C8 reset context: phase × pointer × read (8); C9 X (4); C10 read of an unloaded cell (1); C11 junk `last_in` when idle / `valid ∧ last` (2). Code coverage (Verilator): line, branch, toggle.

## 6. Mutation

33 mutants (see `mutation/mutate_bias.py`): `ready_in`/`load_done` (4); write path: address, truncated data, `valid` removed (5); pointer: does not wrap to 0, increments without valid, junk `last_in`, broken `frame_start`, wrong wrap, changed priority (7); read path: lane shift, lane swap, +1 offset, truncated `rd_base`, dropping the 3 low bits, read-through-write (6); `rd_valid` (3 variants) and no data hold (4); reset: removed clear, synchronous, wrong polarity, blocking writes (7). Survivors are classified as equivalent within the contract (with justification) or as bench gaps.

## 7. Completion criteria

- [ ] The golden model self-check passes.
- [ ] Every test passes with ≥ 10 cocotb seeds and ≥ 50 Verilator seeds; no assertion fires.
- [ ] Functional, line, branch and toggle coverage are 100%.
- [ ] Every non-equivalent mutant is caught; any caught only by a soft check is recorded as a question for the spec owner.
- [ ] Each REQ-BMEM is cross-checked; ambiguities are recorded in the sign-off report.
