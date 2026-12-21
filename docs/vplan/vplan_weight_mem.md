# Verification plan `weight_mem` (CONVX v4.0)

| Item | Content |
| --- | --- |
| Module | `weight_mem` (`rtl/weight_mem.sv`, RTL in the project, **not modified**) |
| Spec | CONVX v4.0 Sections 6.2, 2.3, 2.4, 0.5, 3.2, 7.3; REQ-WMEM-01 … 05 |
| Plan version | v1.0, 2026-12-02 |
| Environment | (A) Icarus 12 + cocotb 2.1, 4-state. (B) Verilator 5.020 + SVA, 2-state. Two independently written reference models. |
| Verified configuration | Default parameters (`K_MAX = 5`, `MAX_CIN = MAX_COUT = 64`, 8×8 tile, `ACT_WIDTH = 8`): `DEPTH = 1600`, `ADDR_W = 11`, 512-bit word. Other parameters are **not** verified. |

## 1. Scope and input contract

**In scope:** sequential loading of one 512-bit word per cycle (`ready_in`, 11-bit write pointer, `last_in`, `load_done`); `frame_start` returns the pointer to 0 without clearing contents **and latches** `cfg_kernel_size`, `cfg_num_cin_tiles`; the read address formula `((cout_tile*K + ky)*K + kx)*num_cin_tiles + cin_tile` uses the **latched** values; 1-cycle read latency (`rd_valid`), data held when `rd_en = 0`; unpacking of `rd_weight[i][j]` from bits `[(8i+j)*8 +: 8]`; asynchronous reset; independence from data/cfg/counters in unused cycles.

**Contract (assumptions, stated explicitly):**
- `frame_start` comes with `cfg_kernel_size ∈ {1, 3, 5}` and `cfg_num_cin_tiles ∈ 1..8` (Section 6.1).
- Read taps lie within the latched layer: `ky, kx < K`, `cin_tile < num_cin_tiles`, `cout_tile ≤ 7` (the address is then ≤ 1599).
- One load is ≤ 1600 words and ends with `last_in`; the first word is not in the same cycle as `frame_start` (spec 7.3 step 6: load after `START`).
- No read (`rd_en`) in the same cycle as a write (`valid_in`): the FSM reads only in `S_RUN` after loading is finished.
- No loading during reset; after reset `frame_start` must be issued before reading.
- Reset is released on the falling clk edge (REQ-SYS-04); it may be asserted at any time, including a short pulse with no clock edge.
- Reading an **unloaded** address is undefined (Section 6.2): the bench still allows it (the value is not checked, only timing is checked).

**Out of scope:** connection to `control_fsm` / `line_buffer` / `pe_array` / `conv_accel_top` (system level); non-default parameters; behavior outside the contract (only **described** in WMEM-13, not a requirement).

## 2. Verification architecture

| Component | Role |
| --- | --- |
| `model/weight_model.py` | Cycle-accurate register-level model; `None` = unknown memory cell (spec 0.5). `test_weight_model.py`: (1) the address formula is compared with a **nested enumeration order** for every (K, num_cin_tiles, num_cout_tiles), 45 360 taps, independent of the formula; (2) the register model is compared with the spec-level model (list of words per layer) on 300 random sequences. |
| `tb/weight_mem/test_weight.py` | Per-cycle scoreboard; checks the **internals** (`wr_ptr`, latched `kernel_size`, `num_cin_tiles`, `rd_addr`, each cell just written, full sweep of all 1600 cells); checks combinational `ready_in`, `load_done`; checks there is no combinational input-to-output path; checks immediate reset; each word read is also compared with the **word loaded at the traversal-order position** (checked independently of the address formula); functional coverage. Boundary cycles always carry JUNK cfg, data, last and counters (including out-of-contract values and X). |
| `sva/weight_sva.sv` + `tb/.../sv/tb_weight.sv` | Separate SV reference (array + "loaded" flags + pointer + cfg), compared every cycle; SVA concurrently; constrained-random bench, 2 reset styles (before the rising edge / short pulse after the rising edge), `frame_start` in the same cycle as a read, extreme taps (addresses 0 and 1599). |
| `mutation/mutate_weight.py` | 58 mutants, each altering exactly 1 place; run in three modes: full cocotb, cocotb port-only view, Verilator. |

## 3. Test list (cocotb)

| ID | Goal | REQ |
| --- | --- | --- |
| WMEM-01 | Every (K ∈ {1,3,5}) × (num_cin_tiles 1..8), layers with all 8 cout tiles: every tap reads the word loaded at its traversal-order position cout_tile→ky→kx→cin_tile; plus 9 layers with few cout tiles; read before loading (unknown cell) | 01, 04; Section 2.3 |
| WMEM-02/03 | `ready_in` always 1; `load_done` = `valid ∧ last` for every combination, with random `rd_en` | 01, 03 |
| WMEM-03 | Load of n ∈ {1, 2, 3, 7, 8, 9, 63, 64, 65, 199, 200, 201, 799, 800, 1023, 1024, 1025, 1598, 1599, 1600}; the next load starts at 0; a junk `last_in` when `valid = 0` does not return the pointer to 0; full memory sweep after each load | 01 |
| WMEM-04 | `frame_start` at 12 pointer positions (0 … 1599), contents not cleared; combined with a read in the same cycle (uses the OLD cfg) | 02 |
| WMEM-05 | Cfg is latched only at `frame_start`: junk/out-of-contract/X cfg in every other cycle does not change the address; all 24 (K, num_cin_tiles) combinations on a full memory | 02 |
| WMEM-06 | Single reads, bursts, reads with gaps; `rd_valid` delayed by 1; data held when `rd_en = 0` | 04 |
| WMEM-07 | 64 lanes: each lane has its own byte (including negative bytes); 64 words with only 1 non-zero lane | 05 |
| WMEM-08 | Walking-1/0 across all 512 bits, extremes, 0x55/0xAA; all 1600 addresses | 01, 05 |
| WMEM-09 | Reset: {before, after the rising edge, **short pulse with no clock edge**} × pointer {0, mid} × read {idle, busy}; `wr_ptr`, latched cfg, `rd_valid` return to 0; memory contents kept; reloading starts at 0 | spec 0.5, 02 |
| WMEM-10 | X/Z: reset while all inputs are X; data/last/cfg/counters are X in unused cycles | spec 0.5 |
| WMEM-11 | Constrained random, with write/read/`frame_start`/reset density varying by phase | all |
| WMEM-12 | 9 ResNet-8 runs (Section 7.4) in FSM order (cin → kx → ky → cout_tile → ox), 3 pixels per run | 04; spec 7.4 |
| WMEM-13 | **Describes** behavior outside the contract (the bench checks are disabled): (a) `frame_start` in the same cycle as a write; (b) read and write to the same address in the same cycle; (c) write during reset; (d) read right after reset without `frame_start`; (e) read of an unloaded cell; (f) tap outside K (address ≥ 1600); (g) loading more than 1600 words without `last_in` | recorded |

## 4. Assertions (SVA, Verilator)

| ID | Content |
| --- | --- |
| SVA-W1 | `ready_in` is always 1 |
| SVA-W2 | `rd_addr` equals the reference formula (latched K, ncin) in every `rd_en` cycle |
| SVA-W3 | `load_done = valid_in ∧ last_in` |
| SVA-W4 | `rd_valid` equals the reference; SVA-W10: `rd_valid == $past(rd_en)` (enabled only after ≥ 1 clean edge since reset) |
| SVA-W5 | `wr_ptr` equals the reference pointer every cycle |
| SVA-W6 | Latched `kernel_size`, `num_cin_tiles` equal the reference |
| SVA-W7 | `rd_weight` is correct when `rd_valid`, for any cell the reference marks "loaded" |
| SVA-W8 | The cell just written is correct every cycle; full sweep of all 1600 cells every 4096 cycles |
| SVA-W9 | Asynchronous reset clears `rd_valid`, `wr_ptr`, latched cfg immediately; SVA-W11: `frame_start` ⇒ `wr_ptr = 0` one cycle later |
| Soft | `rd_weight` holds its value when `rd_valid = 0`; goes to 0 after reset (the spec only says this in prose, see Q-WMEM-01) |

## 5. Functional coverage (cocotb, target 100%)

C1 load length (7 bins); C2 (K, num_cin_tiles) read (24); C3 data class {0, all-1, walking-1, walking-0, random} (5); C4 each address written (1600); C5 each address read (1600); C6 read run/gap patterns (6); C7 `frame_start` at pointer {0, mid, 1599} (3); C8 reset context: phase × pointer × read (8); C9 X (5); C10 read of an unloaded cell (1); C11 junk `last_in` when idle / `valid ∧ last` (2); C12 tap (ky, kx) by K (35); C13 every cout_tile 0..7 and cin_tile 0..7 (16); C14 cfg changes without `frame_start` / `frame_start` with a read (2); C15 addresses 0, 1599, ct = 7 with K = 5 and ncin = 8 (3). Code coverage (Verilator): line, branch, toggle.

## 6. Mutation

58 mutants (see `mutation/mutate_weight.py`): `ready_in`/`load_done` (4); write path: data truncated/swapped, shifted address, `valid` removed (6); pointer: does not return to 0, increments without valid, junk `last_in`, broken `frame_start`, wrong wrap, changed priority (7); cfg latching: every cycle, no latching, truncated bits, swapped fields, blocked by valid (7); address formula: each term swapped/missing, wrong coefficients, using the unlatched `cfg_*`, truncating each operand, `ADDR_W`, `DEPTH` (16); read path: data hold, `rd_valid` (4 variants), read-through-write (6); lane unpacking (3); reset: removing the clear of each flop, synchronizing each block, wrong polarity, blocking writes (10). Survivors are classified as equivalent within the contract (with justification) or as bench gaps.

## 7. Completion criteria

- [ ] The golden model self-check passes.
- [ ] Every test passes with ≥ 10 cocotb seeds and ≥ 20 Verilator seeds; no assertion fires.
- [ ] Functional, line, branch and toggle coverage are 100%.
- [ ] Every non-equivalent mutant is caught; any caught only by a soft check is recorded as a question for the spec owner.
- [ ] Each REQ-WMEM is cross-checked; ambiguities are recorded in the sign-off report.
