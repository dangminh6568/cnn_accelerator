# Sign-off report for module `cfg_reg_block` (v4.0)

| Item | Content |
| --- | --- |
| Module | `cfg_reg_block` (`rtl/cfg_reg_block.sv`, RTL in the project, **not modified**; copied verbatim from `cfg_reg_block.sv`) |
| Spec | CONVX v4.0 (Draft) Sections 6.1, 2.4, 5.5, 7.3, 7.4; REQ-CFG-01 … 09; REQ-SYS-05, 06, 07; OI-03, 04, 05, 11 |
| Test plan | `docs/vplan_cfg_reg_block.md` (v1.0) |
| Date | 2026-12-05 |
| Tools | Icarus 12 + cocotb 2.1 (4-state); Verilator 5.020 (SVA, coverage); Python 3.13 |
| **Conclusion** | **PASSED within the input contract in vplan Section 1, default parameters. No bug found in the RTL.** Three known risks (OI-03, 04, 05: Section 5) were confirmed by simulation, and there are 4 minor notes for the spec owner (Section 6). |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS: the window **counting** == spec-style formula over 3 060 configurations (K × stride × pad × size 1 … 256); 9 ResNet-8 runs give the right output/pad; register write/read |
| cocotb (Icarus), 13 tests | **11/11 seeds PASS 13/13**; each seed ≈ 1.48 million ns simulated, ≈ 17 s |
| Port-only mode (cocotb) | PASS 13/13 (seed 1; `done` observed only through `STATUS`) |
| Verilator + SVA | **25/25 seeds PASS** × 100 000 cycles (≈ 108 000 cycles/seed): ≈ 58 000 writes, ≈ 44 000 reads, ≈ 1 600 `frame_start` (≈ 2 700 STARTs blocked by `cfg_error`), ≈ 4 400 `soft_reset`, ≈ 200 resets (3 styles), ≈ 57 000 checks of `out_h` and `out_w`; no assertion fired |
| Lint `-Wall` | 23 warnings, none functional: 20 WIDTHEXPAND (compare/add between 3-bit `kernel_size` and 10-bit `in_*`; `in_channels + 7` is 8-bit, overflowing only when `in_channels ≥ 249`, already an error region), 2 WIDTHTRUNC (`pad_total >> 1` truncated to 3 bits: the largest value is 2, checked in the self-test), 1 UNUSEDSIGNAL (`wdata[31:20]`) |

The two environments use two independently written references (Python and SV; both compute `out_h/out_w/pad` by **counting** windows, not repeating the RTL formula) and reach the same conclusion.

**FAILs / bench holes found along the way (none are RTL bugs).**
1. cfg03 first run: the bench wrote START with `busy_in = 1` in the last step (a contract violation, the bench blocks it itself) → fixed to use `wdata = 2`.
2. Verilator, assertions `a_wen0`, `a_done_hold`: false reports with a short reset pulse between two clock edges (the asynchronous reset clears registers while the sampled `rst_n` is still 1) → added the `rst_hit` flag to exclude exactly this case.
3. Verilator: a concurrent assertion with `errs++` in the `else` block made Verilator report an Internal Error → only `$error` remains.
4. **Mutation exposed 3 holes in the SV bench (not the RTL):** (a) the bench never wrote to unknown/alias addresses so the mutant "drop address bit 7" survived in Verilator mode → added a branch writing to arbitrary addresses (including `0x88`, `0x09 … 0x0B`, `0x1C`); (b) the first exhaustive sweep phase never wrote `LAYER_CFG1`, so `in_channels = 0` ⇒ `cfg_error = 1` and the derived values were not checked; (c) the `cfg_error` sweep phase left `LAYER_CFG1` at an erroneous value while sweeping `in_height`, so 3 mutants on the `in_height`/`in_width` boundaries survived in Verilator mode. All three were fixed at the root, then all 25 seeds and 151 mutants were rerun.

## 2. Cross-check against the spec

| REQ / clause | Checked by | Result |
| --- | --- | --- |
| CFG-01 (after reset every field = 0, `cfg_error = 1`, including POST_CFG) | CFG-01, 10; SVA-C1 (asynchronous reset, instant) | Pass; 3 reset styles × DONE 0/1; STATUS after reset = `0b100` |
| CFG-02 (write updates the field on the rising edge; other addresses leave state unchanged) | CFG-02, 12; SVA-C2 | Pass: walking-1/0 over 32 bits × 5 registers; **256 addresses × 4 data patterns**; no aliasing (0x88, 0x09 … 0x0B, 0x1C); unused bits ignored |
| CFG-03 (`frame_start` exactly 1 cycle when `wen ∧ CTRL ∧ wdata[0] ∧ ¬cfg_error`) | CFG-03; SVA-C3 | Pass: exhaustive over 17 states (valid + 16 error kinds) × `wen` × 256 addresses × `wdata[1:0]`; START ignored on error, no response other than `STATUS.ERROR` |
| CFG-04 (`soft_reset` when `wen ∧ CTRL ∧ wdata[1] ∧ ¬busy_in`) | CFG-03; SVA-C4 | Pass; **not** blocked by `cfg_error` (usable right after reset); `wdata = 3` issues both pulses |
| CFG-05 (`STATUS = {ERROR, DONE, BUSY}`; DONE set/hold/clear, `frame_start` takes priority) | CFG-04, 12; SVA-C5 | Pass: START in the same cycle as `done_in` ⇒ DONE = 0; an erroneous START does not clear DONE; `SOFT_RESET` and a write to STATUS do not clear DONE; BUSY is a combinational path from `busy_in` |
| CFG-06 (`cfg_error` exactly per the list) | CFG-05; SVA-C6 | Pass: full-range sweep of every field (K 0 … 7, stride 0 … 3, channels 0 … 255, size 0 … 1023, `skip_shift` 0 … 31 × `skip_en`), every boundary cell (64/65, 256/257, 23/24); each of the 11 error causes is seen as the **sole** cause (C2 11/11) |
| CFG-07 (derived values per formula, combinational, 4 bits represent 8) | CFG-06, 11; SVA-C7 | Pass: exhaustive over every size 1 … 256 (h and w) × K × stride × pad; tile count 1 … 8 (including the value 8); 9 ResNet-8 runs match the spec table |
| CFG-08 (`rdata = 0` when `ren = 0`) | CFG-07; SVA-C8 | Pass, even when `addr` is X |
| CFG-09 (`POST_CFG`: `[0]` relu_bypass, `[1]` skip_en, `[6:2]` skip_shift) | CFG-08 | Pass: 128 combinations, unused bits read 0 |
| REQ-SYS-05, 06 | Bench contract | Not a property of the module; a violation is only **described** in CFG-13 (Section 5) |

## 3. Coverage

| Type | Result |
| --- | --- |
| Functional (cocotb, C1 … C15) | **100%** at every seed 1 … 11 (`zz_coverage` requires 100% to pass) |
| Line (Verilator, 10 seeds merged) | **21/21** |
| Branch | **10/10** |
| Toggle | 296/308. The remaining 12 bits are `rdata[31:20]`: **structurally unreachable**, because the widest register (LAYER_CFG2) uses only 20 bits |

## 4. Mutation testing (151 mutants, exactly 1 edit each)

Three modes: (1) full cocotb (including the internal `done` check), (2) port-only cocotb, (3) Verilator + SVA.

| Classification | Count | Notes |
| --- | --- | --- |
| Caught in **all three** modes | **144** | Address/decode/alias (13 − 1), bit truncation on write (17), reset (20), `wen` (2), `cfg_error` (28), `frame_start`/`soft_reset` (11), DONE (7), `rdata` layout (14), derived values (27), wrongly connected ports (5) |
| Survived, **equivalent within the contract** | 2 | `wr_gated_busy` (block configuration writes while busy) and `fs_gated_busy` (block START while busy): exactly the fix directions for OI-04 and OI-03 in the spec; the contract forbids the host from doing either, so it is unobservable at the ports. This is a **better** design, not a bug |
| Survived, **structurally equivalent** | 5 | `pad_h_ge` (`>=` instead of `>`: when both sides are equal, the difference is 0); `pad_top_valid_ungated`, `pad_left_valid_ungated` (the `pad_mode ?` gate is redundant because in VALID `pad_total = 0` for every size ≥ K); `pad_h_scaled_s1`, `pad_w_scaled_s1` (at stride 1, `(out−1)` or `out` both give the same `⌊pad_total/2⌋` since K is odd: exhaustive check of 768 configurations, 0 differences) |
| Survived, **bench hole** | **0** | |

**144/144 non-equivalent mutants are caught in all three modes; the 7 survivors are all justified.**

## 5. Out-of-contract behaviour (CFG-13, described only, bench checks off)

| Situation | Observation | Reference |
| --- | --- | --- |
| Valid START while `busy_in = 1` | `frame_start = 1`: there is no blocking | **Confirms OI-03** |
| Write `LAYER_CFG0` (K = 5) while `busy_in = 1` | Takes effect at once (`cfg_kernel_size = 5`) | **Confirms OI-04** |
| VALID, K = 3, 1×2 image | `cfg_error = 0` but `cfg_out_h = 1023`, `cfg_out_w = 0` (unsigned overflow) | **Confirms OI-05** |
| `wen` and `ren` in the same cycle, same address | `rdata` returns the **old** value; the new value is readable the next cycle | Not in the spec |

## 6. Notes and questions for the spec owner

| ID | Content | Proposal |
| --- | --- | --- |
| Q-CFG-01 | OI-05: `cfg_error` does not catch `VALID ∧ in < K`; `START` is accepted and `control_fsm` receives `out_h = 1023` / `out_w = 0` (runs very long or forever, see FSM-12 of `control_fsm`) | Add the error condition `pad_mode = VALID ∧ (in_height < K ∨ in_width < K)`. ResNet-8 uses only SAME so it is not hit |
| Q-CFG-02 | `cfg_error` does not check `out_h × out_w × num_cout_tiles ≤ 2048` when `skip_en = 1` (REQ-SYS-13, OI-17, Q-SKIP-02) | Add this error condition (every value is already here, combinational) |
| N-CFG-01 | Two redundant but correct expressions: the `pad_mode ?` gate in `cfg_pad_top/left` (VALID always has `pad_total = 0`) and `(out − 1)` in the stride-1 branch (`out` gives the same result with odd K). Not wrong, only harder to read | Keep or simplify; if even K is allowed later, the `(out − 1)` expression starts to matter |
| N-CFG-02 | `STATUS.BUSY` is a **combinational** path from `busy_in` (not through a flop); `rdata` is combinational in `addr` and `ren`; `frame_start` is combinational in the bus. Valid per the spec (REQ-CFG-03, 08) but when connected to a real bus there is a critical path `wdata → frame_start → control_fsm` | Record for timing (OI-18) |
| OI-03 / OI-04 | Confirmed by simulation (Section 5); the `¬busy_in` fix direction was checked as contract-compatible (two equivalent mutants in Section 4) | Fixing the RTL is safe for this whole bench |

## 7. Lessons (for DV learners)

1. **Check derived values by COUNTING, not by a second formula.** The formulas `ceil(in/s)`, `floor((in−K)/s)+1` are what the RTL uses too; counting window positions is the root definition, so it also catches mistaken understanding of the formula.
2. **Go exhaustive when the space is small.** 1 … 256 sizes × 12 combinations of (K, stride, pad) is only ≈ 3 000 writes; exhaustive is far cheaper than arguing that random has covered everything.
3. **Mutation checks the bench too.** All three bench holes in Section 1 (no writes to unknown addresses, `LAYER_CFG1` never written, channels left at an error value) surfaced because a mutant survived in Verilator mode. 100% code coverage does **not** reveal this: every line ran, but nobody compared the result.
4. **A "surviving" mutant needs proof, not a guess.** `pad_h_scaled_s1` looks like a hole; the exhaustive check showed `⌊K/2⌋ = ⌊(K−1)/2⌋` for odd K, so it really is equivalent. Record the evidence, do not force the bench to "catch" it.
5. **cfg_reg_block's contract is a contract with the host**, not with other modules: OI-03/04 are process errors based on REQ-SYS-05/06, so the right handling is a bench that obeys the contract and **separately describes** the violating behaviour.

## 8. Limitations (not checked at module level)

- How other modules use `cfg_*` (checked in those modules and in `conv_accel_top`); wiring of `frame_start`, `soft_reset`, `busy_in`, `done_in` at the top (OI-01).
- The full APB protocol (no `pready`, `pslverr`, no wait states): only the simple `addr/wdata/wen/ren` interface was checked.
- Behaviour on violating REQ-SYS-05/06 is only described; non-default parameters; timing/synthesis (OI-18).

## 9. Completion criteria

- [x] Golden model self-test passes.
- [x] Every test passes ≥ 10 cocotb seeds (11) and ≥ 20 Verilator seeds (25); no assertion fired.
- [x] Functional 100%; line 100%; branch 100%; toggle misses only 12 unreachable bits (justified).
- [x] Every non-equivalent mutant caught (144/144); the 7 survivors are justified; 0 bench holes.
- [x] Every REQ-CFG-01 … 09 cross-checked; ambiguities recorded in Section 6.

## 10. How to rerun

```bash
cd <extracted directory>
scripts/run_cfg.sh            # 11 cocotb seeds (≈ 4 minutes) + PORT_ONLY + 25 Verilator seeds
python3 mutation/mutate_cfg.py all all    # 151 mutants × 3 modes (≈ 1 hour with 2 CPUs)
```
Requirements: Python 3.13, cocotb 2.1, Icarus 12, Verilator 5.020. Environment variables: `SEED`, `N_RAND`, `PORT_ONLY=1`, `FAST=1`.

## 11. File list

`rtl/cfg_reg_block.sv` · `model/cfg_model.py`, `model/test_cfg_model.py` · `tb/cfg_reg_block/{Makefile,test_cfg.py,sv/tb_cfg.sv,sv/main_cov.cpp}` · `sva/cfg_sva.sv` · `mutation/mutate_cfg.py` · `scripts/run_cfg.sh` · `docs/vplan_cfg_reg_block.md`, `docs/signoff_cfg_reg_block.md`
