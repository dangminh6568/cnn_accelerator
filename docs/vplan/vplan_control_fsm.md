# Verification plan `control_fsm` (CONVX v4.0)

| Item | Content |
| --- | --- |
| Module | `control_fsm` (`rtl/control_fsm.sv`, RTL in the project, **not modified**) |
| Spec | CONVX v4.0 Sections 6.11, 2.2, 5.2 – 5.5, 7.3, 7.4; REQ-FSM-01 … 09; OI-02, OI-03, OI-04, OI-06, OI-07, OI-17 |
| Plan version | v1.0, 2026-12-04 |
| Environment | (A) Icarus 12 + cocotb 2.1, 4-state. (B) Verilator 5.020 + SVA, 2-state. Two independently written references (Python and SV), both **decoding the tap position with div/mod from the tap index**, without reusing the incrementing counters of the RTL. |
| Verified configuration | Default parameters (`MAX_DIM = 256` so `DIM_W = 10`, `PIPE_DELAY_TREE = 5`, `PIPE_DELAY_TOTAL = 9`, `COUT_TILE = 8`). Other parameters are **not** verified. |

## 1. Scope and input contract

**In scope:** the state sequence `S_IDLE → S_LOAD_WEIGHT → S_LOAD_BIAS → [S_LOAD_SKIP] → S_RUN → S_DRAIN → S_DONE → S_IDLE`; `busy`, `done` (1-cycle pulse); tap issue order `cin_tile → kx → ky → cout_tile → ox → oy`, 1 tap/cycle when not stalled, total `out_h × out_w × num_cout_tiles × K² × num_cin_tiles`; stall due to `ofifo_almost_full` (**only at group boundaries**) and `window_ready = 0` (**every cycle**); the flags `first_in_acc`, `last_in_acc`, `bias_rd_en`, `bias_rd_base` delayed by exactly `PIPE_DELAY_TREE` cycles and only when a tap was really issued; `S_DRAIN` lasting `PIPE_DELAY_TOTAL + 1` cycles; `S_LOAD_SKIP` entered only when `cfg_skip_en = 1` and `skip_load_done` having no effect when `skip_en = 0`; asynchronous reset.

**Contract (assumptions, stated explicitly):**
- `cfg_*` is stable from `frame_start` to the end of `S_DONE` (REQ-SYS-06, REQ-FSM-08); it is **junk** (including out-of-range values and X) in `S_IDLE` and `S_DONE` when `busy = 0` and there is no `frame_start`.
- `cfg_kernel_size ∈ {1, 3, 5}`, `num_cin_tiles, num_cout_tiles ∈ 1..8`, `out_h, out_w ≥ 1` (Section 1.1; `cfg_error = 0`).
- `frame_start` only in `S_IDLE` (REQ-SYS-05), with a valid cfg in that cycle.
- The pulses `weight_load_done`, `bias_load_done`, `skip_load_done` come in the order weight → bias → skip, each no earlier than the cycle after the previous pulse and no earlier than the cycle after `frame_start` (REQ-SYS-08, OI-06). `skip_load_done` may appear at any time when `skip_en = 0` (REQ-SYS-14).
- `window_ready` and `ofifo_almost_full`: any pattern but finite (the bench uses bursty patterns that always terminate). Values outside `S_RUN` are don't-care (including X in the Icarus bench).
- Reset is released on the falling clk edge (REQ-SYS-04); it may be asserted at any time, including a short pulse with no clock edge.

**Out of scope:** the real `window_ready` from `line_buffer` (OI-02 needs `line_buffer` + FSM running together); the real `output_fifo` (OI-07: the `almost_full` threshold, needs a K = 1 stress with the real FIFO); top-level connections (AND gate on `skip_mem.rd_en`, `rd_valid` versus `acc_out_valid`); behavior outside the contract (only **described** in FSM-12, not a requirement).

## 2. Verification architecture

| Component | Role |
| --- | --- |
| `model/fsm_model.py` | Cycle-accurate register-level model (A). Tap position = `decode(n)` by div/mod. `test_fsm_model.py`: (1) `decode` matches the nested `itertools.product` loop of Section 2.2 over 576 configurations, 589 680 taps; (2) the model runs 300 layers, and the tap sequence and first/last flags delayed by 5 cycles match the hand-written loop. |
| `tb/control_fsm/test_fsm.py` | Per-cycle scoreboard against (A), plus **independent checks (B)** straight from the ports: tap sequence == `itertools.product`; first/last/`bias_rd_en`/`bias_rd_base` flags exactly 5 cycles after a real tap (tap history), 0 in every other cycle; the stall rule (`tap = ¬(¬wr ∨ (boundary ∧ af))`, boundary computed from the **observed** tap count); `done` exactly `PIPE_DELAY_TOTAL + 2 = 11` cycles after the last tap; **internal** checks (`fsm_q`, 6 counters); no X on `busy/done/tap_rd_en/flags`; immediate reset; functional coverage. The host automatically drives the load pulses according to the model state with a configurable delay. |
| `sva/fsm_sva.sv` + `tb/.../sv/tb_fsm.sv` | Separate SV reference (state, tap index, delay registers) + 3 concurrent properties; constrained-random bench: random layers (K, ncin, ncout, out_h, out_w including 256), load delays, stall patterns, 2 reset styles, junk cfg in `S_IDLE`/`S_DONE`, arbitrary skip pulses when `skip_en = 0`. |
| `mutation/mutate_fsm.py` | 87 mutants, each altering exactly 1 place; three modes: full cocotb, cocotb port-only view, Verilator (cocotb runs in `FAST` mode: the heaviest tests are dropped, every check is kept). |

**Tool note.** Icarus 12 does not accept an enum assignment from a ternary operator without a cast (valid per SV; Verilator accepts it). `tb/control_fsm/Makefile` creates a copy ONLY for Icarus using `sed` (adding `fsm_t'( … )`); the original RTL is not modified.

## 3. Test list (cocotb)

| ID | Goal | REQ |
| --- | --- | --- |
| FSM-01 | Every (K ∈ {1,3,5}) × (num_cin_tiles 1..8) × (num_cout_tiles 1..8) = 192 configurations, 1 – 6 pixels per layer, random load delays: tap order == nested loops, tap count, delay flags; the largest configuration `K = 5, 8, 8` with random stalls | 02, 03, 04 |
| FSM-02 | State sequence, `busy`, `done` pulse, `S_DRAIN` lasting 10 cycles (measured as last tap → done latency = 11); load pulse delays {1, 2, 5, 17} × {1, 2, 6} × {1, 3, 9}, `skip_en` 0/1; waiting 30 cycles for a load: `busy = 1`, no tap | 01, 06, 07 |
| FSM-03 | `skip_en = 0`: random `skip_load_done` in every state never enters `S_LOAD_SKIP`; `skip_en = 1`: waits in `S_LOAD_SKIP` for up to 40 cycles | 01, 09 |
| FSM-04 | Stall at **every** position in a group (18 positions, K=3, cin=2): `af` held for 25 cycles blocks only at the boundary, `wr = 0` blocks everywhere, both together; random patterns with density up to 95%; K = 1 | 05 |
| FSM-05 | 5-cycle delay flags; 1-tap group (K=1, cin=1): `first = last` every cycle; `bias_rd_base` = cout_tile × 8 up to 56; bubbles between groups | 03, 04 |
| FSM-06 | `out_w` 256, `out_h` 256, 100, 255; 10-bit `oy`/`ox` | 02 |
| FSM-07 | Reset in 7 states × 3 styles (before the edge, after the edge, short pulse with no clock edge): `busy/done/tap/flags` go to 0 immediately, the FSM returns to `S_IDLE`, the next layer runs correctly from the start; reset while taps are in flight in the pipe | spec 0.5, 01 |
| FSM-08 | Back-to-back layers, `frame_start` in the first `S_IDLE` cycle after `S_DONE`; junk cfg in `S_IDLE`/`S_DONE`; `oy` ends at `out_h` but the next layer runs from 0 | 01 |
| FSM-09 | X/Z: reset while all inputs are X; `cfg_*` is X in `S_IDLE`/`S_DONE`; `window_ready`, `ofifo_almost_full` are X outside `S_RUN`; load pulses are X outside the wait states | spec 0.5 |
| FSM-10 | Constrained random: configuration, load delays, stall patterns, don't-care modes, random reset | all |
| FSM-11 | 9 ResNet-8 runs (Table 1.4.2): without stalls the tap count == the ideal cycles of each run (total 206 848) and 0 stall cycles; runs 4, 7 (K = 1) with extra random stalls | 02; Section 1.4.2 |
| FSM-12 | **Describes** behavior outside the contract (the bench checks are disabled): (a) `frame_start` while running; (b) early `bias_load_done` (OI-06); (c) early `skip_load_done` (OI-17); (d) `weight_load_done` in the same cycle as `frame_start`; (e) `cfg_out_w = 0`; (f) `cfg_num_cin_tiles = 0` | recorded |

## 4. Assertions (SVA, Verilator)

| ID | Content |
| --- | --- |
| SVA-F1/F2 | `busy`, `done` follow the reference state |
| SVA-F3 | `tap_rd_en` follows the stall rule (tap index, `window_ready`, `ofifo_almost_full`) |
| SVA-F4 | When there is a tap: `(oy, ox, cout, ky, kx, cin)` == the decode of the tap index |
| SVA-F5/F6 | `first_in_acc`, `last_in_acc`, `bias_rd_en`, `bias_rd_base` == the reference delay registers |
| SVA-F7/F8 | `fsm_q` and the 6 internal counters == the reference (every cycle) |
| SVA-F9 | Asynchronous reset clears the state, counters and flags immediately |
| SVA-F10 … F12 | `done` is a 1-cycle pulse; `tap_rd_en ⇒ busy`; `done ⇒ ¬busy` |

## 5. Functional coverage (cocotb, target 100%)

C1 7 states; C2 8 state transitions; C3 (K, ncin) 24; C4 (K, ncout) 24; C5 `out_w` 6 bins; C6 `out_h` 6 bins; C7 `skip_en` 0/1; C8 group size {1, 2, 3–8, 9–72, 73+}; C9 `bias_rd_base` ∈ {0, 8, …, 56} (8); C10 stall kind (wr low at boundary / mid-group, af blocking / ignored mid-group, both) (5); C11 weight/bias/skip load delay × {1, 2–5, 6+} (9); C12 reset: 7 states × 3 styles (21); C13 X (4); C14 special cases: `frame_start` in the first `S_IDLE` cycle, junk `skip_load_done` when `skip_en = 0`, corners (ncin, ncout) ∈ {1, 8}², `ox` wrapping when `out_h > 1`, back-to-back layers (5). Code coverage (Verilator): line, branch, toggle.

## 6. Mutation

87 mutants (see `mutation/mutate_fsm.py`): state transitions (exit condition of each state, mixing up load pulses, dropping the skip branch, `S_RUN` exit condition missing each component, `S_DRAIN` length, `S_DONE`) (24); `busy`/`done` in each state (9); counters (wrap condition of each level, no increment, wrong step, no return to 0, `S_IDLE` not clearing) (19); stall (6 + 2 boundary definitions); delay flags (pipe depth, not gated by `tap_rd_en`, `first/last_in_kernel` missing each component, wrong source and delay of `bias_rd_en` / `bias_rd_base`) (22); output gating (3); reset (removing the clear of each flop group, synchronizing) (7). Survivors are classified as equivalent within the contract, **structurally redundant** (not observable: for example `S_IDLE` clearing counters that are already 0), or bench gaps.

## 7. Completion criteria

- [ ] The golden model self-check passes.
- [ ] Every test passes with ≥ 10 cocotb seeds and ≥ 20 Verilator seeds; no assertion fires.
- [ ] Functional, line, branch and toggle coverage are 100%.
- [ ] Every non-equivalent mutant is caught; structurally redundant mutants are justified; any caught only by a soft check is recorded as a question for the spec owner.
- [ ] Each REQ-FSM is cross-checked; ambiguities are recorded in the sign-off report.
