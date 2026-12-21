# Re-verification of control_fsm with the OI-02 fix (BUG-LBUF-01)

**Subject:** `rtl_fix/control_fsm_fixed.sv` (fix inside control_fsm, line_buffer untouched).
**The fix:** `oy_prev_q <= oy_cnt_q; oy_settling = (oy_cnt_q != oy_prev_q); s_run_stall = (at_group_boundary && ofifo_almost_full) || !window_ready || oy_settling;`

## Results
| Item | Result |
|---|---|
| Model self-test (FSM_FIX=1) | PASS: 576 configurations, 589 680 taps match the nested loops |
| cocotb, 11 seeds × 13 tests | 143/143 PASS |
| Verilator + SVA (`+fixed`) | 0 fail / 25 seeds |
| Cost | exactly 1 stall cycle each time `oy` changes: ResNet-8 gains Σ(out_h−1) = **159** cycles on 206 848 (0.08%); fsm11 checks each run exactly |
| Tap count | unchanged (206 848), tap order unchanged |

## Bench changes
- Model/SVA/B3 have a FIXED mode (`FSM_FIX=1`, `+fixed`): a tap is blocked for exactly 1 cycle after `oy` changes.
- fsm11: expects `n_stall == out_h − 1` per run when FIXED, and 0 for the original.
- **Bench lesson (seed 4):** the old watchdog `300·total+3000` cycles falsely reported a "hang". With the extreme `wr`/`af` pattern (0.8/0.8, burst 12) a K1 3x6 layer needs ~400 cycles/tap; when it reported, 46/54 taps had run. Not a livelock: `oy_settling` lasts only 1 cycle because `oy_prev_q` updates every cycle. Switched to a progress-based watchdog (fail if 4000 cycles pass with no new tap).

## Remaining limitations
- The fix must be accepted by the RTL owner before it becomes spec (proposal: update REQ-FSM, adding 1 cycle after `oy` changes).

## Mutation for the fix (`oy_prev_q` / `oy_settling`): 11 mutants

Three independent layers of checking: cocotb module (Icarus, 1 seed), Verilator + SVA `+fixed` (4 seeds), system `conv_accel_top` (TOP-10 K = 1 and TOP-11 ResNet). `mutation/mutate_settle.py`.

| Mutant | cocotb | SVA | System | Conclusion |
|---|---|---|---|---|
| `no_settle` (remove the restriction = original) | caught | caught | caught (67/972 wrong words) | Caught in all 3 layers |
| `ne_to_eq` (`!=` to `==`) | caught | caught | caught | Caught in all 3 layers |
| `prev_never` (`oy_prev_q` never updates) | caught | caught | caught | Caught in all 3 layers |
| `prev_ox` (compare with `ox_cnt_q`) | caught | caught | caught | Caught in all 3 layers |
| `settle_2cyc` (wait 2 cycles) | caught | caught | **survived** | Data correct, only the **cost** is wrong; caught thanks to the exact 1-cycle check at module level (B3, fsm11) |
| `settle_only_k1` (only when K = 1) | caught | caught | **survived** | Same as above: cost wrong for K = 3, 5 |
| `gt_instead` (`>` instead of `!=`) | survived | survived | survived | Equivalent: in `S_RUN` `oy` only increases; the difference is only in `S_IDLE` |
| `low_bit_only` (compare bit 0) | survived | survived | survived | Equivalent: `oy` increases by exactly 1 each time |
| `only_boundary` (add `∧ at_group_boundary`) | survived | survived | survived | Equivalent: `oy` changes only right after a group ends, so the next tap is always at a boundary |
| `rst_prev_ones` (reset `oy_prev_q` = 1…1) | survived | survived | survived | Equivalent: only causes 1 stall cycle in `S_IDLE` |
| `settle_stall_af_too` (add a redundant term) | survived | survived | survived | Equivalent: the term is covered by `oy_settling` |

**6/11 caught, 5 survivors all equivalent, 0 bench holes.** Lesson: the two "data correct, cost wrong" mutants are caught only because the module bench checks the **exact stall count**; the system bench (data comparison only) misses them. To catch them at system level, add a check `cycles − taps = Σ(out_h − 1)` per run.
