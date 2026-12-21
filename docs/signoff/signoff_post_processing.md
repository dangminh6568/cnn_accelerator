# Sign-off report for module `post_processing` (v4.0)

| Item | Content |
| --- | --- |
| Module | `post_processing` (`rtl/post_processing.sv`, RTL in the project, **not modified**; read and checked line by line against the version in the project) |
| Spec | CONVX v4.0 (Draft, 2026-11-24) Sections 4.2, 4.3, 4.4, 6.9; REQ-POST-01 … 11 |
| Test plan | `docs/vplan_post_processing.md` (v1.0) |
| Date | 2026-12-01 |
| Tools | Icarus 12 + cocotb 2.1 (4-state); Verilator 5.020 (SVA, coverage); Python 3.13 + NumPy |
| **Conclusion** | **PASSED within the input contract in vplan Section 1. No bug found.** 3 open questions for the spec owner (Section 8), none blocking sign-off. The timing of the 3-input adder (OI-14) is **not verified**, because simulation cannot answer that question. |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS (hand example of Section 4.4; the bit budget of Section 4.3 matches the bound 3 247 439 872 on the negative side (positive side 3 239 051 263); NumPy `int64` 2·10⁶ samples; two formulations of the model agree over 60 000 cycles with resets) |
| cocotb (Icarus), 16 tests | **11/11 seeds PASS 16/16**; each seed ≈ 46 600 cycles, ≈ 25 000 valid transactions matched (×8 lanes); 0 soft warnings |
| Verilator + SVA | **50/50 seeds PASS** × 200 000 cycles: 5 043 246 output words matched, 28 372 random resets (both styles), 0 assertions fired, 0 soft-check violations |
| Port-only mode (cocotb, inner-stage checks off) | Catches exactly the same 37 mutants as the full mode |

The two environments use two independently written reference models (Python integers; 64-bit `longint` in SVA) and reach the same conclusion on all 41 mutants.

## 2. Cross-check against the spec

| REQ | Checked by | Result |
| --- | --- | --- |
| POST-01 (formula, floor, ReLU, saturation) | POST-01…06, 12, SVA-P2 | Pass |
| POST-02 (latency 3, 1 transaction/cycle) | POST-07, 12, SVA-P1 | Pass |
| POST-03 (no ghost valid) | every test (valid compared each cycle), SVA-P1/P1b | Pass |
| POST-04 (configuration sampling points) | POST-09, `cfg_*` mutants | Pass |
| POST-05 (data when valid = 0 has no effect) | POST-07, 11, 12 | Pass |
| POST-06 (asynchronous reset, cancels in-flight transactions) | POST-10, 12b, SVA-P6 | Pass |
| POST-07 (no X when valid) | POST-11 (Icarus) | Pass |
| POST-08 (skip, no 33-bit overflow) | POST-05, 06 | Pass |
| POST-09 (bypass) | POST-02, 03, 04 | Pass |
| POST-10 (`skip_en = 0` ⇒ `skip_in` ignored, even X) | POST-05, 05b, 11 | Pass |
| POST-11 (arithmetic shift of negatives) | POST-04, mutant `shift_logical` | Pass |
| REQ-SYS-15 (module part) | POST-13 | Pass at formula level; the full v3.0 regression belongs at system level |

## 3. Coverage

- **Functional (cocotb, 100% at every seed):** P1 12/12; P2 7/7; P3 27/27; P4 5/5; P5 32/32; P6 8/8; P7 16/16; P8 20/20; P9 4/4. The Verilator bench adds: 16/16 pipeline states at reset.
- **Code (Verilator, 3 seeds merged, RTL file alone):** line 12/12, branch 12/12, **no line or branch untouched**. Toggle 585/658: the 73 untouched points are all bits of the input ports `acc_in`, `bias_in`, `skip_in`. A self-written toggle monitor in the bench counts every bit in both directions (8 lanes × 32/32/8 bits) and gives **0 missing bits** in just 1 seed, so I regard this as an artefact of how Verilator counts toggles on unpacked arrays at ports, not a stimulus hole. I have not pinned down the exact cause inside Verilator.
- **Lint (`verilator --lint-only -Wall`):** 3 WIDTHEXPAND warnings, at `skip_ext[i] = skip_in[i]` (sign extension 8 → 33 bits) and two comparisons of `shifted[i]` with `MAX_VAL`/`MIN_VAL` (type `int`). All three are signed → signed extensions, as intended; checked with negative data at every position and with the mutant `skip_zero_extend` (caught).

## 4. Mutation (41 mutants)

| Group | Mutants | Result |
| --- | --- | --- |
| Stage 1 | `skip_shl_to_shr`, `skip_shift_trunc4`, **`skip_zero_extend`** (BUG-ACC-01 class), `skip_en_ignored`, `skip_en_inverted`, `skip_off_leaks_skip`, `sum_drop_bias`, `sum_sub_bias`, `sum_drop_skip`, `sum_trunc32`, `lane_rotate_acc/bias/skip` | 13/13 caught |
| Stage 2 | `relu_bypass_ignored`, `relu_bypass_inverted`, `relu_sign_bit31`, `relu_always_on` | 4/4 caught |
| Stage 3 | `shift_logical`, `shift_trunc4`, `sat_hi_off1`, `sat_lo_off1`, `sat_hi_removed`, `sat_lo_removed`, `max_val_126`, `min_val_127` | 8/8 caught |
| Valid and reset | `valid_lat2`, `valid_stage2_skip`, `valid_stuck1`, `rst_no_valid_out`, `rst_no_v1`, `rst_no_v2`, `rst_sync`, `rst_active_high` | 8/8 caught |
| Configuration sampling points | `cfg_rs_N1`, `cfg_rs_N`, `cfg_rb_N`, `cfg_se_Nm1` | 4/4 caught (thanks to POST-09) |
| Caught only by the soft check | `stage3_ungated` (quant_out changes when valid = 0), `rst_no_qout_clear` (reset does not clear `quant_out`) | 2, see Q-POST-01 |
| Survived | `stage1_ungated`, `stage2_ungated` | 2, **equivalent** (below) |

**Mutation score: 37/39 non-equivalent mutants caught by hard checks; 39/39 counting soft checks.**

The two surviving mutants are equivalent, with justification: removing the condition `if (acc_valid_in)` (stage 1) or `if (bias_in_done)` (stage 2) only makes the intermediate register take garbage data in cycles where that stage's valid flag is 0. The next stage reads the register only in cycles where its valid flag is 1, so the garbage never reaches the port and is not read in an inner stage. This holds for all four logic states and for receiving X data.

## 5. Findings

**No functional bug.** Q-ACC-03 of the `accumulator_bank` report asked to review `post_processing` for the BUG-ACC-01 pattern (a ternary mixing an unsized literal with signed operands): this pattern is **not present** in the RTL (the author wrote explicit `if/else` and signed variables, with comments), and the mutant reproducing exactly this class of fault (`skip_zero_extend`) is caught in the first tests. Q-ACC-03 is considered closed for this module.

## 6. Lessons

- Middle stages invisible from the ports are still worth checking (`sum`, `relu_out`), because a fault there can be masked by a later stage on ordinary data. Still, for this module the port-only mode catches all the mutants, so the inner-stage check is a safety net, not the deciding factor.
- Configuration sampling points (skip_*@N, relu_bypass@N+1, requant_shift@N+2) are a kind of requirement that **shows up only when the configuration-stability assumption is deliberately violated**; without a test changing configuration midway, all 4 `cfg_*` mutants would survive.
- While building it, the testbench itself caused three false errors and one warning, none an RTL bug: (1) a test vector with `acc = 2³¹` lies outside the INT32 range and was silently truncated when driving the bus (the bench now asserts the range before driving); (2) an unpacked array declared `[8]` instead of `[7:0]` reversed the lane order on Verilator (Icarus joins by index, Verilator by position); (3) the "hold value when valid = 0" check did not account for a short reset pulse between two clock edges, creating ≈ 480 false soft alarms; (4) Verilator warned that `case (nxt() % k)` has a side effect. How to tell a bench bug from an RTL bug: run two environments and print intermediate values before concluding.

## 7. Limitations (stated plainly)

1. **The same author** wrote the golden model, the SVA and read the spec. Two independent formulations and per-REQ cross-checking reduce but do not eliminate the risk of a shared misunderstanding. An independent reader of the spec should review the Section 2 table.
2. Mutation is 41 hand-written faults, not an automatic mutation tool; the existence of faults outside this family is not ruled out.
3. Verilator is 2-state: X/Z is checked only on Icarus (POST-11).
4. Formal has not been run. For this module formal (proving `quant_out` = the Section 4.2 formula for every input within the contract) would close the problem completely over the whole 33-bit space, instead of sampling; worth doing with a free tool (SymbiYosys).
5. **OI-14 (timing of the 3-input adder with a 5-bit shift) is not verified.** It needs synthesis and STA (e.g. Yosys + OpenSTA); simulation says nothing about this. If a stage must be split, `PIPE_DELAY_TOTAL` becomes 10 and this whole plan (latency 3, sampling points) must be updated.
6. The bench reads the inner level through the hierarchical references `dut.sum`, `dut.relu_out`, `dut.bias_in_done`, `dut.relu_done`; if renamed, the wrapper and SVA fail to compile (a loud failure, not a silent one).
7. Integration not checked (source of `acc_valid_in` from `accumulator_bank.acc_out_valid`, `bias_in`/`skip_in` in the correct cycle): belongs to `conv_accel_top` (OI-01).
8. POST-09 changes configuration every cycle, outside the assumption of REQ-SYS-07. This is deliberate to check the sampling points; it does not prove the RTL is safe if the host changes configuration while running (OI-04).

## 8. Open questions

| ID | Content | Status |
| --- | --- | --- |
| Q-POST-01 | The spec says (prose, not a REQ) "`quant_out` is meaningful only when `quant_valid_out = 1`; otherwise it keeps the old value", and says nothing about the value of `quant_out` after reset. The RTL holds the value when valid = 0 and clears it to 0 on reset. Two mutants (`stage3_ungated`, `rst_no_qout_clear`) are caught only by the soft check. **The spec owner needs to decide**: promote it to REQ-POST-12 (hold the value; 0 after reset) or declare it don't-care. If don't-care, these two mutants become equivalent and the soft check can be dropped. | Open |
| Q-POST-02 | `post_processing` has no protection against contract violation: `acc_in = INT32_MAX`, `bias_in = INT32_MAX`, `skip = 127`, `skip_shift = 23` give an ideal sum of 5 360 320 510 (> 2³²−1), overflowing 33 bits and giving a wrong result (POST-14 records it: overflow to −3 229 614 082). In the system `|acc| ≤ 26 214 400` is guaranteed by `accumulator_bank` and `skip_shift > 23` is blocked by `cfg_error` **only when `skip_en = 1`**. Proposal: once `conv_accel_top` exists, add system assertions `|acc_out| ≤ 26 214 400` and `skip_shift ≤ 23` when `skip_en`, instead of protecting inside the module. | Proposed |
| Q-POST-03 | OI-14 (timing): synthesis data is needed before fixing DR-05. | Open (OI-18) |

## 9. Completion criteria

- [x] Golden model self-test passes.
- [x] 16 tests pass 11 cocotb seeds; 50 Verilator seeds; no assertion fired.
- [x] Functional coverage 100%; line/branch 100%; input-port toggle complete (separate monitor).
- [x] Mutation 37/39 hard-caught, 2 caught only softly (Q-POST-01), 2 equivalent with justification.
- [x] Every REQ-POST-01 … 11 cross-checked.
- [ ] Q-POST-01 needs a spec-owner decision; OI-14 not verified.

## 10. How to rerun

```bash
scripts/run_post.sh 11 50          # self-test + 11 cocotb seeds + 50 Verilator seeds
cd tb/post_processing && SEED=1 N_RAND=30000 make          # one cocotb seed
SEED=1 PORT_ONLY=1 make                                      # port-only
python3 mutation/mutate.py all     # 41 mutants, writes build/mut/results.json
RTL=/path/to/post_processing.sv make                         # run on a different RTL (e.g. a mutant)
```

Requirements: Icarus 12, Verilator 5.020, `pip install cocotb numpy`.

## 11. File list

`rtl/post_processing.sv` · `model/post_model.py`, `model/test_post_model.py` · `tb/post_processing/{Makefile, post_processing_wrap.sv, test_post.py}` · `tb/post_processing/sv/{tb_post.sv, main_cov.cpp}` · `sva/post_sva.sv` · `mutation/mutate.py` · `scripts/run_post.sh` · `docs/vplan_post_processing.md`, `docs/signoff_post_processing.md`
