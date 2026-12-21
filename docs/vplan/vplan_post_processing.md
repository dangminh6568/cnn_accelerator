# Verification plan `post_processing` (CONVX v4.0)

| Item | Content |
| --- | --- |
| Module | `post_processing` (`rtl/post_processing.sv`, RTL in the project, **not modified**) |
| Spec | CONVX v4.0 Sections 4.2, 4.3, 4.4, 5.2, 6.9; REQ-POST-01 … 11; REQ-SYS-07, REQ-SYS-15 (the module's part) |
| Plan version | v1.0, 2026-12-01 |
| Environment | (A) Icarus 12 + cocotb 2.1, 4-state. (B) Verilator 5.020 + SVA, 2-state. The two environments use two **independently written** reference models. |

## 1. Scope and assumptions

**In scope:** the 3-stage function (ADD_BIAS + SKIP, RELU with bypass, REQUANT + SATURATE), 3-cycle latency, throughput of 1 transaction/cycle, valid flags, asynchronous reset, the sampling point of each configuration signal, independence from data when `acc_valid_in = 0` or `skip_en = 0`, v3.0 compatibility at formula level.

**Input contract (assumptions, stated explicitly):**
- `|acc_in| ≤ 26 214 400` (Section 4.3), `bias_in` over the full INT32 range, `skip_in` over the full INT8 range.
- `skip_shift ∈ [0, 23]` when `skip_en = 1`. When `skip_en = 0`, `skip_shift` and `skip_in` are arbitrary, including X (REQ-POST-10).
- `requant_shift ∈ [0, 31]`.
- The configuration is **stable** for the whole layer (REQ-SYS-07) as a system assumption. **Test POST-09 alone deliberately violates this assumption** (changing configuration every cycle) in order to check exactly the *cycle at which* each stage samples the configuration (Section 6.9). The other tests change the configuration only when they want to check the effect of the change.
- Reset is released on the falling clk edge (REQ-SYS-04); it may be asserted at any time.

**Out of scope:** timing/PPA of the 3-input adder (OI-14, needs synthesis); integration with `accumulator_bank`, `bias_mem`, `skip_mem`, `output_fifo` (system level, awaiting `conv_accel_top`); behavior when the input contract is violated (only recorded in POST-14).

## 2. Verification architecture

| Component | Role |
| --- | --- |
| `model/post_model.py` | Golden model using Python integers (no overflow). Two independent formulations: per **transaction** (`txn_expect`, following the configuration sampling points of Section 6.9) and per **stage register** (`PostPipe`). `test_post_model.py` self-checks: the hand examples of Section 4.4, the bit budget of Section 4.3, comparison with NumPy `int64` on 2·10⁶ samples, and the two formulations matching over 60 000 cycles with random resets. |
| `tb/post_processing/test_post.py` | Cycle-accurate scoreboard (compared every cycle, not only when valid), port checks + internal stage checks (`sum`, `relu_out`, `bias_in_done`, `relu_done` through the wrapper), check that there is no combinational input-to-output path, immediate-reset check, X/Z check, functional coverage. |
| `sva/post_sva.sv` + `tb/.../sv/tb_post.sv` | SVA on Verilator. The reference is computed with 64-bit `longint`, **without reusing the RTL expressions**. Constrained-random bench, random reset in two styles (before/after the rising edge, including a short pulse with no clock edge). |
| `mutation/mutate.py` | 41 mutants, each altering exactly 1 place, run in both environments (and cocotb in port-only view mode). |

## 3. Test list (cocotb)

| ID | Goal | REQ |
| --- | --- | --- |
| POST-01 | Fingerprint: each lane has its own value; walking-one per lane for `acc`, `bias`, `skip`, both positive and negative signs | POST-01 |
| POST-02 | ReLU around 0, `relu_bypass` 0/1, several `requant_shift` values | POST-01, 09 |
| POST-03 | Saturation boundaries 126/127/128 and −129/−128/−127, **every** `requant_shift` 0..31, bypass 0/1, 3 low-bit patterns (0, all-1, random) | POST-01 |
| POST-04 | Arithmetic shift with negative numbers under bypass: `−1 >>> 1 = −1`, sweep `requant_shift` 0..9 | POST-11 |
| POST-05 | `skip_shift` 0..23 × extreme skip (−128, −1, 0, 1, 127, random) × bypass; comparison pairs `skip_en = 1/0` on the same data | POST-08, 10 |
| POST-05b | `skip_en = 0` with `skip_shift` 24..31 or X and `skip_in` X: must be ignored | POST-10 |
| POST-06 | Extremes: `acc = ±26 214 400`, `bias = INT32_MIN/MAX`, `skip = −128/127`, `skip_shift = 23`: `sum` up to ±3.2·10⁹ (needs the 33rd bit); every `requant_shift` | POST-08 |
| POST-07 | Valid stream: 1 transaction/cycle continuously; run 1..17 × gap 1..12; single pulses; junk data when valid = 0 | POST-02, 03, 05 |
| POST-09 | **Configuration sampling points**: toggle each field at cycles N−1 … N+3; the result may change only at the stage's sampling point (skip_*@N, relu_bypass@N+1, requant_shift@N+2) | POST-04 |
| POST-10 | Asynchronous reset: 8 pipeline states × {before, after the rising edge}; in-flight transactions are discarded; reset mid continuous stream | POST-06 |
| POST-11 | X/Z: reset while all inputs are X; X on data when valid = 0; `skip_in` X when `skip_en = 0`; X configuration in cycles no stage samples | POST-05, 07, 10 |
| POST-12 | Constrained random (85% of transactions aimed at saturation boundaries/0), valid density and configuration-change frequency varying by phase | all |
| POST-12b | Same as POST-12 but with random reset | POST-06 |
| POST-13 | v3.0 at formula level: `relu_bypass = 0`, `skip_en = 0` ⇒ `min(127, max(0, acc+bias) >> rs)` written separately, output ∈ [0, 127] | REQ-SYS-15 (module part) |
| POST-14 | Record (not a requirement): `acc` outside the range of Section 4.3 makes `sum` overflow 33 bits | Section 4.3 |

## 4. Assertions (SVA, Verilator)

| ID | Content |
| --- | --- |
| SVA-P1/P1b | `quant_valid_out == acc_valid_in` delayed by exactly 3 cycles; no ghost valid after reset |
| SVA-P2 | Each lane is correct when `quant_valid_out`, using `$past` at the configuration sampling points, `longint` reference |
| SVA-P3 | ReLU on (`relu_bypass` at N+1 = 0) ⇒ `quant_out ≥ 0` (a contract independent of the reference) |
| SVA-P4a/b | `bias_in_done` = valid delayed by 1; `relu_done` = valid delayed by 2 |
| SVA-P5a/b | `sum` (stage 1) and `relu_out` (stage 2) are correct when that stage's valid flag = 1 |
| SVA-P6 | Asynchronous reset clears `quant_valid_out`, `bias_in_done`, `relu_done` immediately |
| SVA-P7 (soft) | `quant_out` holds its value when valid = 0; goes to 0 if there was a reset (the spec only says "keeps the old value" in prose, see Q-POST-01) |

## 5. Functional coverage (cocotb, target 100%)

| ID | Bin | Bins |
| --- | --- | --- |
| P1 | Result by (kind, bypass): ReLU clipped to 0, 0, mid positive, exactly 127, upper saturation; (bypass) additionally mid negative, exactly −128, lower saturation | 12 |
| P2 | `requant_shift`: 0, 1, 2-7, 8-15, 16-23, 24-30, 31 | 7 |
| P3 | `skip_shift` {0, 1-7, 8-15, 16-22, 23} × skip {−128, negative, 0, positive, 127}; `skip_en = 0` with skip = 0 / junk | 27 |
| P4 | Extremes of `sum`: ≥ 2³¹, positive INT32, 0, negative INT32, < −2³¹ | 5 |
| P5 | Each lane × {0, mid positive, 127, negative} | 32 |
| P6 | Valid pattern: run 1, 2-3, 4-8, 9+; gap 1, 2-3, 4-8, 9+ | 8 |
| P7 | Pipeline state at reset (8) × {before, after the rising edge} | 16 |
| P8 | Configuration sampling points: 4 fields × 5 offset cycles (−1 … +3) | 20 |
| P9 | X: junk data when valid = 0, X `skip_in` when disabled, X inputs at reset, X configuration in idle cycles | 4 |

Code coverage (Verilator): line, branch, toggle of `post_processing.sv`.

## 6. Mutation

41 mutants, each altering exactly 1 place (see `mutation/mutate.py`): stage 1 (skip: shifted the wrong direction, truncated bits, zero-extension instead of sign-extension — the BUG-ACC-01 class of defect —, removed/inverted `skip_en`, missing bias/skip, `sum` truncated to 32 bits, lane offset), stage 2 (removed/inverted bypass, sign test using bit 31), stage 3 (logical shift, truncated `requant_shift`, saturation thresholds off by 1 / removed / wrong), valid and reset (wrong latency, stuck valid, forgotten flag clear, synchronous reset, wrong polarity), gating (a stage without a valid condition), configuration sampling points (`requant_shift` early by 1 and 2 cycles, `relu_bypass` early by 1, `skip_en` late by 1). Surviving mutants must be classified as equivalent (with justification) or testbench gaps.

## 7. Completion criteria

- [ ] The golden model self-check passes.
- [ ] Every test passes with ≥ 10 cocotb seeds and ≥ 50 Verilator seeds; no assertion fires.
- [ ] Functional coverage 100%; line/branch coverage 100%.
- [ ] Every non-equivalent mutant is caught; a mutant caught only by a soft check is recorded as a question for the spec owner.
- [ ] The spec is cross-checked against each REQ-POST; ambiguities are recorded in the open-questions section of the sign-off report.
