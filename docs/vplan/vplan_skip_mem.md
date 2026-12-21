# Verification plan `skip_mem` (CONVX v4.0)

| Item | Content |
| --- | --- |
| Module | `skip_mem` (`rtl/skip_mem.sv`, RTL in the project, **not modified**) |
| Spec | CONVX v4.0 Sections 6.12, 2.2, 2.4, 0.5, 5.4, 7.3, 7.4; REQ-SKIP-01 … 06; DR-04; OI-17 |
| Plan version | v1.0, 2026-12-03 |
| Environment | (A) Icarus 12 + cocotb 2.1, 4-state. (B) Verilator 5.020 + SVA, 2-state. Two independently written reference models. |
| Verified configuration | Default parameters (`COUT_TILE = 8`, `ACT_WIDTH = 8`, `SKIP_DEPTH = 2048`): 64-bit word, `ADDR_W = 11`. Other parameters are **not** verified. |

## 1. Scope and input contract

**In scope:** sequential loading of one 64-bit word per cycle (`ready_in`, 11-bit write pointer, `last_in`, `load_done`); `frame_start` returns **both** pointers to 0 without clearing contents; sequential read via `rd_ptr` (each `rd_en` returns the next word, no address from the FSM); 1-cycle read latency (`rd_valid`), data held when `rd_en = 0`, `rd_ptr` increments only on `rd_en`; unpacking of `rd_skip[j]` from bits `[8j +: 8]`; asynchronous reset; independence from data/`last_in` in unused cycles.

**Contract (assumptions, stated explicitly):**
- One load is ≤ 2048 words and ends with `last_in` (REQ-SYS-13).
- No `frame_start` in the same cycle as `valid_in` or `rd_en` (spec 7.3: load after `START`; read only in `S_RUN`).
- No read (`rd_en`) in the same cycle as a write (`valid_in`).
- No loading during reset.
- Reads proceed sequentially from address 0 (after `frame_start` or reset); after reset `frame_start` is not needed because both pointers return to 0.
- Reset is released on the falling clk edge (REQ-SYS-04); it may be asserted at any time, including a short pulse with no clock edge.
- Reading an address **not loaded in this layer** is undefined (Section 6.12): the bench still allows it (values are not checked when unknown, only timing is checked).

**Out of scope:** the AND gate `bias_rd_en ∧ cfg_skip_en` at the top (#38) and the connection to `post_processing` (#39) (system level); non-default parameters; behavior outside the contract (only **described** in SKIP-13, not a requirement).

## 2. Verification architecture

| Component | Role |
| --- | --- |
| `model/skip_model.py` | Cycle-accurate register-level model; `None` = unknown memory cell (spec 0.5). `test_skip_model.py`: compares the register model with a **spec-level** model (a list of words per layer; the k-th read returns the k-th word) on 300 random sequences, plus the group-order example `(oy, ox, cout_tile)`. |
| `tb/skip_mem/test_skip.py` | Per-cycle scoreboard; checks the **internals** (`wr_ptr`, `rd_ptr`, each cell just written, full sweep of all 2048 cells); checks combinational `ready_in`, `load_done`; checks there is no combinational input-to-output path; checks immediate reset; each read is also compared with the **word loaded at position g** (`pend_exp`, checked independently of the register model); functional coverage. Boundary cycles always carry data, with a JUNK `last_in` (including X). |
| `sva/skip_sva.sv` + `tb/.../sv/tb_skip.sv` | Separate SV reference (array + "loaded" flags + two pointers), compared every cycle; SVA concurrently; constrained-random bench, 2 reset styles (before the rising edge / short pulse after the rising edge), long load phases (up to 2048 words) and long read phases with no `frame_start`/reset (so `rd_ptr` reaches 2047 and wraps). |
| `mutation/mutate_skip.py` | 46 mutants, each altering exactly 1 place; run in three modes: full cocotb, cocotb port-only view, Verilator. |

## 3. Test list (cocotb)

| ID | Goal | REQ |
| --- | --- | --- |
| SKIP-01 | Every cell holds a unique word; load n ∈ {2048, 1, 8, 100, 2048}; sequential read 0 … n−1: the k-th read returns the k-th loaded word; read before loading (unknown cell) | 01, 04, 06 |
| SKIP-02 | `ready_in` always 1; `load_done` = `valid ∧ last` for every combination, with random `rd_en` | 01, 03 |
| SKIP-03 | Load n ∈ {1, 2, 3, 7, 8, 9, 63, 64, 65, 511, 512, 513, 1023, 1024, 1025, 2046, 2047, 2048}; the next load starts at 0; a junk `last_in` when `valid = 0` does not return the pointer to 0; full memory sweep after each load | 01 |
| SKIP-04 | `frame_start` on the grid (`wr_ptr` ∈ {0, 1, 7, 64, 511, 1024, 2046, 2047}) × (`rd_ptr` ∈ {0, 1, 2, 9, 100, 1500, 2047}): both return to 0; the first three reads afterwards return the 3 newly loaded words; contents are not cleared | 02, 04 |
| SKIP-05 | Single reads, bursts, reads with gaps; `rd_valid` delayed by 1; `rd_ptr` increments only on `rd_en`; data held when `rd_en = 0` | 04 |
| SKIP-06 | Group order `(oy, ox, cout_tile)`: ResNet-8 runs 3/6/9 (32×32×2 = 2048, 16×16×4 = 1024, 8×8×8 = 512 words) and 3 small layers (3×5×3, 1×1×1, 4×4×8); reads interleaved with bubbles like the real pipeline; a layer with only `frame_start` followed by another `frame_start` | 06; Sections 2.2, 7.4 |
| SKIP-07 | 8 lanes: each lane has its own byte (including negative bytes); words with only 1 non-zero lane | 05 |
| SKIP-08 | Walking-1/0 across all 64 bits, extremes, 0x55/0xAA; all 2048 addresses, 3 offsets | 01, 05 |
| SKIP-09 | Reset: {before, after the rising edge, **short pulse with no clock edge**} × write pointer {0, mid} × read {idle, busy}; `wr_ptr`, `rd_ptr`, `rd_valid` return to 0; contents kept; after reset, load and read start at 0 (no `frame_start` needed) | spec 0.5, 02 |
| SKIP-10 | X/Z: reset while all inputs are X; `data`/`last` are X in unused cycles | spec 0.5 |
| SKIP-11 | Constrained random, with write/read/`frame_start`/reset density varying by phase | all |
| SKIP-12 | 9 ResNet-8 runs: runs with skip (3, 6, 9) load 2048/1024/512 words and read them all; runs without skip only `frame_start` (no load, no read); the following run still starts at 0 | 06; spec 7.4 |
| SKIP-13 | **Describes** behavior outside the contract (the bench checks are disabled): (a) `frame_start` in the same cycle as a write; (b) `frame_start` in the same cycle as a read; (c) read and write to the same address in the same cycle; (d) write during reset; (e) reading more than the words loaded; (f) reading 2050 times; (g) loading 2050 words without `last_in` | recorded |

## 4. Assertions (SVA, Verilator)

| ID | Content |
| --- | --- |
| SVA-S1 | `ready_in` is always 1 |
| SVA-S3 | `load_done = valid_in ∧ last_in` |
| SVA-S4 | `rd_valid` equals the reference; SVA-S10: `rd_valid == $past(rd_en)` (enabled only after ≥ 1 clean edge since reset) |
| SVA-S5 | `wr_ptr` equals the reference write pointer every cycle |
| SVA-S6 | `rd_ptr` equals the reference read pointer every cycle |
| SVA-S7 | `rd_skip` is correct when `rd_valid`, for any cell the reference marks "loaded" |
| SVA-S8 | The cell just written is correct every cycle; full sweep of all 2048 cells every 4096 cycles |
| SVA-S9 | Asynchronous reset clears `rd_valid`, `wr_ptr`, `rd_ptr` immediately; SVA-S11: `frame_start` ⇒ `wr_ptr = rd_ptr = 0` one cycle later |
| Soft | `rd_skip` holds its value when `rd_valid = 0`; goes to 0 after reset (the spec only says this in prose, see Q-SKIP-01) |

## 5. Functional coverage (cocotb, target 100%)

C1 load length (7 bins); C3 data class {0, all-1, walking-1, walking-0, random} (5); C4 each address written (2048); C5 each address read (2048); C6 read run/gap patterns (6); C7 `frame_start` at `wr_ptr` {0, mid, 2047} (3) and at `rd_ptr` {0, mid, 2047} (3); C8 reset context: phase × pointer × read (8); C9 X (3); C10 read of an unloaded cell (1); C11 junk `last_in` when idle / `valid ∧ last` (2); C12 ResNet-8 layers with skip (3); C13 reset when `rd_ptr` ≠ 0 (1). Code coverage (Verilator): line, branch, toggle.

## 6. Mutation

46 mutants (see `mutation/mutate_skip.py`): `ready_in`/`load_done` (4); write path: data truncated/swapped, shifted address, `valid` removed (6); write pointer: does not return to 0, increments without valid, junk `last_in`, broken `frame_start`, wrong wrap, changed priority (7); **read pointer**: `frame_start` does not clear / returns to 1, does not increment, increments every cycle, increments on write, step of 2, wraps at 1024, cleared by `last_in`, changed priority (9); read address (uses `wr_ptr`, off by ±1) (3); read path: data hold, `rd_valid` (4 variants), read-through-write (6); lane unpacking (2); `DEPTH` (1); reset: removing the clear of each flop, synchronizing each block, wrong polarity, blocking writes (8). Survivors are classified as equivalent within the contract (with justification) or as bench gaps.

## 7. Completion criteria

- [ ] The golden model self-check passes.
- [ ] Every test passes with ≥ 10 cocotb seeds and ≥ 20 Verilator seeds; no assertion fires.
- [ ] Functional, line, branch and toggle coverage are 100%.
- [ ] Every non-equivalent mutant is caught; any caught only by a soft check is recorded as a question for the spec owner.
- [ ] Each REQ-SKIP is cross-checked; ambiguities are recorded in the sign-off report.
