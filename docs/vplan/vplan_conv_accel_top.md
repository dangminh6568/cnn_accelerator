# Verification plan: `conv_accel_top` (system level, v4.0)

| Item | Content |
| --- | --- |
| DUT | `conv_accel_top.sv` (project, v4.0, "not yet compiled") + 12 real RTL modules. `accumulator_bank` is the version with BUG-ACC-01 fixed (exactly as the file in the project). `control_fsm` runs in two modes: **original** (`FIX=0`) and **OI-02 fixed** (`FIX=1`, `rtl_fix/control_fsm_fixed.sv`) |
| Spec | CONVX v4.0 Sections 7.1 – 7.4, 5.2 – 5.5, 2.2, 2.4, 4.2; REQ-SYS-01 … 15; Table 7.2 #1 – #41; OI-01, 02, 06, 07, 17; N-LBUF-04; Q-SKIP-03 |
| Environment | cocotb 2.1 + Verilator 5.48 (2-state, pip version, because cocotb requires ≥ 5.036). **Icarus 12 cannot be used for the top**: it does not propagate unpacked array ports between instances (`line_buffer.rd_data` is correct inside but X at `pe_array.act_in`); this is a tool limitation, not an RTL bug |
| Reference | Independent Python golden model (`model/top_model.py`), written directly from Sections 2.2/4.2, self-checked against nested loops (`test_top_model.py`) |

## 1. Goals (by risk level)

1. **Correct wiring** of the 41 rows of Table 7.2 (the top has never been compiled/simulated): caught by end-to-end bit-exact comparison and by mutation on `conv_accel_top.sv` itself.
2. **REQ-SYS-01/02**: every output element bit-exact, in the right order, in the right count.
3. **Integration points that individual modules cannot verify**: OI-02 (K = 1), OI-07 (the `almost_full` margin = 0 in the system), Q-SKIP-03 (AND gate #38), `rd_valid == acc_out_valid` (#30, #39), N-LBUF-04, REQ-SYS-14 (junk skip when `skip_en = 0`).
4. **ResNet-8, 9 runs** (Section 7.4) with chained data.

## 2. Invariants checked every cycle (monitor)

| ID | Invariant | REQ / connection point |
| --- | --- | --- |
| I1 | `bias_mem.rd_valid == acc_out_valid` | #30 |
| I2 | `skip_en = 1 ⇒ skip_mem.rd_valid == acc_out_valid`; `skip_en = 0 ⇒ skip_mem.rd_valid = 0` (skip_mem is not read) | #38, #39, REQ-SYS-14, Q-SKIP-03 |
| I3 | `ofifo_overflow = 0` | REQ-SYS-09, OI-07 |
| I4 | `buf_rd_valid == w_rd_valid` | #17, #24 |
| I5 | `wload_ready = bload_ready = skip_ready = 1` | REQ-WMEM/BMEM/SKIP-01 |
| I6 | `done ⇒ ¬busy`; `tap_rd_en ⇒ busy` | REQ-FSM-07 |
| I7 | `out_data` has no X when `out_valid` (meaningful only in 4-state simulation; modules already checked individually) | REQ-POST-07 |
| I8 | Tap count = `out_h·out_w·cout_tiles·K²·cin_tiles`; exactly 1 `done` pulse; output word count = `out_h·out_w·cout_tiles`; pixels accepted ∈ [rows needed × W, H×W] | REQ-FSM-02, REQ-SYS-02 |

## 3. Scenarios

| Test | Content | Covers |
| --- | --- | --- |
| TOP-01 smoke | The example of Section 8 (K3 VALID 8→8 5x5) and a SAME version | REQ-SYS-01 |
| TOP-02 regs | `STATUS` after reset (`ERROR` = 1), START ignored on error, `POST_CFG` read-back, unknown addresses read 0, DONE/BUSY before, during and after a layer; `START` clears `DONE` | REQ-CFG-01, 03, 05; #1 – #4 |
| TOP-03 sweep | 40 random layers (K 1/3/5, stride 1/2, VALID/SAME, Cin, Cout 1..64, skip, relu_bypass, shift), random weight/bias/skip/pixel load rates and `out_ready` | REQ-SYS-01, 02, 10, 13, 14 |
| TOP-03b tiles | All 8×8 combinations of `num_cin_tiles × num_cout_tiles`, spare lanes | REQ-CFG-07, REQ-SYS-10 |
| TOP-03c cfgs | All 12 (K, stride, pad) combinations × 3 image sizes | Section 1.1 |
| TOP-04 extremes | act = w = −128, bias ±2³¹, skip ±128 with `skip_shift` 23, `requant_shift` 0/24/31, K=5 Cin=64 (200-tap group) | REQ-POST-08, 11, Section 4.3 |
| TOP-05 backpressure | Long `out_ready = 0` with 1-tap groups (K=1, Cin ≤ 8) and many configurations; measure the FIFO peak | REQ-SYS-09, OI-07 |
| TOP-06 sequence | 14 back-to-back layers without reset (skip 1→0→1), junk skip when `skip_en = 0`, `soft_reset` while the FIFO still holds data, `soft_reset` while busy ignored | REQ-SYS-14, REQ-FSM-09, REQ-CFG-04, Q-SKIP-03 |
| TOP-07 reset mid | Asynchronous reset (early/late) mid-layer at a random time; the next layer is correct | REQ-SYS-04, REQ-POST-06 |
| TOP-08 cfgerr | 11 error conditions; `error` = 1, START ignored | REQ-CFG-06 |
| TOP-09 N-LBUF-04 | `in_valid` right in the START cycle (host violation), after reset / after a layer / after an aborted layer | N-LBUF-04 |
| TOP-10 OI-02 | K = 1 with many rows, stride 1/2, VALID/SAME | OI-02, REQ-LBUF-07 |
| TOP-11 ResNet-8 | 9 runs per Section 7.4 (`RESNET=1`); runs 4, 7 by default | Sections 7.4, 1.4.2 |

## 4. Coverage (100% required)

C1 12 (K, stride, pad) combinations; C2/C3 `num_cin/cout_tiles` 1..8; C4 4 combinations (skip × relu_bypass); C5 `skip_shift` {0, 1-22, 23}; C6 `requant_shift` {0, 1-30, 31}; C7 full/spare lanes of Cin, Cout; C8 backpressure (almost_full, FIFO 16/16, 1-tap group blocked, released in bursts); C9 sequences (skip 1→0, 0→1, soft_reset with data, ignored when busy, junk skip, mid-run reset); C10 11 configuration errors; C11 N-LBUF-04; C12 slow rate of each stream; C13 9 ResNet runs; C14 extremes.
In `FIX=0` mode, the bins for K = 1 with many rows and C13 are excluded (known to be wrong because of OI-02).

## 5. Mutation testing on `conv_accel_top.sv` (71 mutants, each altering exactly 1 place)

Groups: output port state; each port of each instance (constant 0/1, swapping two signals of the same kind, dropping `last`, dropping `frame_start`); AND gate #38 (removed, turned into OR, turned into constant 0); `pea_valid_in` (only one branch, OR); the sources of `acc_valid_in`, `pe_valid_in`, `acc_valid`; parameters (`PIPE_DELAY_*`, `SKIP_DEPTH`, `MAX_CIN/COUT`, `K_MAX`); 1 control mutant (no-op) to check the tooling. KILLED = the bench fails; the baseline runs `FIX=1`.

## 6. Assumptions and out of scope

- The host obeys REQ-SYS-05/06/08 (OI-03, 04, 06 are only described in the individual modules); there is no test that violates it by writing START while busy.
- Random data covers the full range [−128, 127]; ResNet-8 uses random weights (OI-16: no real quantized model yet).
- No timing/area checks (OI-18), and no parameters other than the defaults except the parameter mutants.
- REQ-SYS-15 (v3.0 versus v4.0): there is no v3.0 RTL to compare against; the golden formula with `skip_en = relu_bypass = 0`, Cin/Cout ≤ 32 coincides with v3.0 and is covered by the sweep.
