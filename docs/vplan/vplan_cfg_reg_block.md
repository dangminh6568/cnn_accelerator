# Verification plan `cfg_reg_block` (CONVX v4.0)

| Item | Content |
| --- | --- |
| Module | `cfg_reg_block` (`rtl/cfg_reg_block.sv`, RTL in the project, **not modified**) |
| Spec | CONVX v4.0 Sections 6.1, 2.4, 5.5, 7.3, 7.4; REQ-CFG-01 … 09; REQ-SYS-05, 06, 07; OI-03, OI-04, OI-05, OI-11 |
| Plan version | v1.0, 2026-12-05 |
| Environment | (A) Icarus 12 + cocotb 2.1, 4-state. (B) Verilator 5.020 + SVA, 2-state. Two independently written reference models. |
| Verified configuration | Default parameters (`MAX_CIN = MAX_COUT = 64`, `CIN_TILE = COUT_TILE = 8`, `MAX_DIM = 256`, `DIM_W = 10`). Other parameters are **not** verified. |

## 1. Scope and input contract

**In scope:** the register map (CTRL 0x00, STATUS 0x04, LAYER_CFG0 0x08, LAYER_CFG1 0x0C, LAYER_CFG2 0x10, REQUANT_CFG 0x14, POST_CFG 0x18); write/read of each field and bit truncation; unused bits read as 0 and are ignored on write; unknown addresses have no effect; `cfg_error` (11 conditions); `frame_start` and `soft_reset` (combinational, write-1-to-pulse); `STATUS = {ERROR, DONE, BUSY}` and the held `DONE` flag; combinational `rdata`, equal to 0 when `ren = 0`; derived values (`cfg_out_h/w`, `cfg_pad_top/left`, `cfg_num_cin/cout_tiles`) for every `K ∈ {1,3,5}`, `stride ∈ {1,2}`, `pad_mode`, size 1 … 256, channels 1 … 64; asynchronous reset.

**Contract (assumptions, stated explicitly):**
- No write to configuration registers while `busy_in = 1` (REQ-SYS-06) and no write of `CTRL.START` while `busy_in = 1` (REQ-SYS-05). Writing `SOFT_RESET`, writing to `STATUS`/unknown addresses, and reading are valid at any time.
- When `wen = 0`, `addr` and `wdata` are junk (including X); when `ren = 0`, `addr` is junk (including X). `wen`, `ren`, `busy_in`, `done_in` are never X outside reset.
- Any written value (including out of range) is valid: `cfg_error` must catch it.
- Reset is released on the falling clk edge (REQ-SYS-04); it may be asserted at any time, including a short pulse with no clock edge.
- `done_in` may appear at any time (REQ-CFG-05 defines the result).
- Derived values are checked only when `cfg_error = 0` (spec REQ-CFG-07) and, for `VALID`, when the size is ≥ `K` (OI-05).

**Out of scope:** how `control_fsm` / `weight_mem` / `line_buffer` use the fields (checked in those modules and at the top); the real APB `rd`/`wr` (no wait states, no `pready`); behavior outside the contract (only **described** in CFG-13, not a requirement).

## 2. Verification architecture

| Component | Role |
| --- | --- |
| `model/cfg_model.py` | Cycle-accurate register-level model. **Derived values are computed by COUNTING windows** (VALID: the number of `y ∈ {0, s, 2s, …}` with `y + K ≤ in`; SAME: the number of `y < in`; `pad_total = max((out−1)·s + K − in, 0)`), not by reusing the RTL formula. `test_cfg_model.py`: compares the counting with the spec-style formula (`floor((in−K)/s)+1`, `ceil(in/s)`) on 3 060 configurations and the example of the 9 ResNet-8 runs (Section 7.4). |
| `tb/cfg_reg_block/test_cfg.py` | Scoreboard compared in **every cycle**: state (cfg_*, `cfg_error`, derived values, `done`) is read before driving the inputs; combinational outputs (`frame_start`, `soft_reset`, `rdata`) are read 1 ns after driving; checks there is no combinational path from the bus to the registers; checks immediate reset; checks the contract; functional coverage. |
| `sva/cfg_sva.sv` + `tb/.../sv/tb_cfg.sv` | Separate SV reference (registers as `int`, window counting with a `for` loop), compared every cycle; SVA concurrently; the bench sweeps exhaustively (derived values for every size, `cfg_error` over the full range of every field including out-of-range 0 … 1023) and then runs constrained random with a simulated FSM (`busy` after `START`, `done_in` at the end), 3 reset styles, writes to unknown/alias addresses. |
| `mutation/mutate_cfg.py` | 151 mutants, each altering exactly 1 place; three modes: full cocotb, cocotb port-only view, Verilator. |

## 3. Test list (cocotb)

| ID | Goal | REQ |
| --- | --- | --- |
| CFG-01 | After reset every field = 0, `cfg_error = 1`, read 9 addresses (STATUS = `0b100`); program then reset again | 01 |
| CFG-02 | Write/read every register with walking-1/walking-0 across all 32 bits, 4 patterns, 60 random values; **all 256 addresses × 4 data patterns** (unknown addresses and addresses near mapped ones do not change state); `wen = 0` with a mapped address and junk data; back-to-back writes every cycle | 02 |
| CFG-03 | Exhaustive `frame_start`/`soft_reset`: 17 states (valid + 16 error kinds) × `busy_in` × `wen` × 256 addresses × 4 `wdata[1:0]` patterns; `soft_reset` is not blocked by `cfg_error` (after reset `cfg_error = 1`) | 03, 04 |
| CFG-04 | STATUS/DONE: set, hold, repeated `done_in`, cleared by a valid START, **START in the same cycle as `done_in` ⇒ DONE = 0**, `done_in` held for 2 cycles, an erroneous START does not clear DONE, `SOFT_RESET` and writing STATUS do not clear DONE; combinational `busy_in`; random | 05 |
| CFG-05 | `cfg_error`: sweep the full range of each field (K 0 … 7, stride 0 … 3, channels 0 … 255, size 0 … 1023, `skip_shift` 0 … 31 × `skip_en`), boundary cells (0, 1, 64, 65, 255, 256, 257, 1023), 1 500 weighted random combinations | 06 |
| CFG-06 | Exhaustive derived values: {VALID, SAME} × K × stride × **every size 1 … 256** (3 h/w permutations to catch h↔w mix-ups); tile counts for channels 1 … 64 (both `in = out` and `in + out = 65`); 1 200 random configurations | 07 |
| CFG-07 | `rdata`: 256 addresses with `ren = 1`; `ren = 0` with unknown addresses and X ⇒ 0; `wen` and `ren` in the same cycle (reads the old value) | 08 |
| CFG-08 | POST_CFG: 128 combinations (relu × skip_en × skip_shift), unused bits, read-back | 09 |
| CFG-10 | Reset: 3 styles (before the edge, after the edge, short pulse with no clock edge) × DONE 0/1 × a write or read in the reset cycle; a write during reset has no effect; reset while all inputs are X; X bus when idle | spec 0.5, 01 |
| CFG-11 | 9 ResNet-8 runs (Section 7.4): the full host flow (write 5 registers, read STATUS, `SOFT_RESET`, START, busy, `done_in`, read DONE); output/pad from a **table independent of the model** | 02, 03, 05, 07 |
| CFG-12 | Constrained random, with write/START/read density varying by phase, a simulated FSM, random reset | all |
| CFG-13 | **Describes** behavior outside the contract (the bench checks are disabled): (a) START while `busy_in = 1` (OI-03); (b) configuration write while `busy_in = 1` (OI-04); (c) VALID with an image smaller than the kernel (OI-05); (d) `wen` together with `ren` | recorded |

## 4. Assertions (SVA, Verilator)

| ID | Content |
| --- | --- |
| SVA-C1 | Every raw field equals the reference register every cycle; asynchronous reset returns every field to 0 and `cfg_error = 1` within 1 ns |
| SVA-C2 | `wen = 0` ⇒ configuration registers unchanged (excluding a reset pulse between two edges) |
| SVA-C3 | `frame_start` ⇔ `wen ∧ addr = CTRL ∧ wdata[0] ∧ ¬cfg_error`; `frame_start ⇒` the condition |
| SVA-C4 | `soft_reset` ⇔ `wen ∧ addr = CTRL ∧ wdata[1] ∧ ¬busy_in` |
| SVA-C5 | DONE: `frame_start ⇒ ¬DONE` next cycle; `done_in ∧ ¬frame_start ⇒ DONE`; held when no event; equals the reference every cycle |
| SVA-C6 | `cfg_error` equals the reference |
| SVA-C7 | Derived values (`cfg_error = 0`): tile counts; `out_h/w`, `pad_top/left` equal the window counting |
| SVA-C8 | `rdata` equals the reference; `ren = 0 ⇒ rdata = 0` |

## 5. Functional coverage (cocotb, target 100%)

C1 write / read addresses (7 registers + 2 classes of unknown addresses, 9 + 9); C2 **sole** cause of error (11); C3 value of K (8), stride (4), pad (2); C4 valid combinations K × stride × pad (12); C5 h and w sizes in 7 bins (7 + 7); C6 `num_cin_tiles`, `num_cout_tiles` 1 … 8 (8 + 8); C7 `frame_start` (5 cases) and `soft_reset` (4); C8 DONE (6 events); C9 STATUS (busy × done × error = 8); C10 reset context (3 styles × DONE 0/1 = 6); C11 X (3); C12 the 9 ResNet-8 runs; C13 `skip_shift` × `skip_en` (10); C14 `wen` ∧ `ren` (1); C15 writing 1 to an unused bit of 5 registers (5). Code coverage (Verilator): line, branch, toggle.

## 6. Mutation

151 mutants (see `mutation/mutate_cfg.py`): address and decoding (13); bit truncation on write (17); reset (20); `wen` (3); each `cfg_error` condition (28); `frame_start`/`soft_reset` (12); DONE (7); `rdata` layout (14); derived values (32: `out_*` 12, `pad_*` 14, tile counts 6); wrongly connected ports (5). Survivors are classified as equivalent within the contract (fixes of OI-03/04), structurally equivalent (with justification), or bench gaps.

## 7. Completion criteria

- [ ] The golden model self-check passes.
- [ ] Every test passes with ≥ 10 cocotb seeds and ≥ 20 Verilator seeds; no assertion fires.
- [ ] Functional, line and branch coverage are 100%; toggle is missing only unreachable parts (with justification).
- [ ] Every non-equivalent mutant is caught.
- [ ] Each REQ-CFG is cross-checked; ambiguities are recorded in the sign-off report.
