# Sign-off report for module `bias_mem` (v4.0)

| Item | Content |
| --- | --- |
| Module | `bias_mem` (`rtl/bias_mem.sv`, RTL in the project, **not modified**; read and checked line by line against the version in the project) |
| Spec | CONVX v4.0 (Draft) Sections 6.3, 0.5, 7.3; REQ-BMEM-01 … 04 |
| Test plan | `docs/vplan_bias_mem.md` (v1.0) |
| Date | 2026-12-02 |
| Tools | Icarus 12 + cocotb 2.1 (4-state); Verilator 5.020 (SVA, coverage); Python 3.13 |
| **Conclusion** | **PASSED within the input contract in vplan Section 1, default parameter configuration. No bug found.** There are 3 questions/risks for the spec owner (Section 8); Q-BMEM-02 is worth reading before writing the system bench. |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS (300 random sequences match the spec model; hand examples) |
| cocotb (Icarus), 13 tests | **11/11 seeds PASS 13/13**; total 533 697 cycles, 281 519 writes, 128 934 reads; 0 soft warnings |
| Verilator + SVA | **50/50 seeds PASS** × 200 000 cycles: 4 357 331 writes, 2 790 692 reads, 24 942 resets (both styles), ≈ 10 million cycle-by-cycle comparisons, 0 assertions fired, 0 soft-check violations |
| Port-only mode (cocotb) | Catches exactly the same 28 mutants as the full mode |

The two environments use two independently written references (Python; SV with a "loaded" flag) and reach the same conclusion on all 33 mutants.

## 2. Cross-check against the spec

| REQ / clause | Checked by | Result |
| --- | --- | --- |
| BMEM-01 (`ready_in` = 1; write at the right `wr_ptr`, increment, return to 0 after `last_in`) | BMEM-01, 02, 04, 08, 11, SVA-B1/B2/B6 | Pass |
| BMEM-02 (`frame_start` ⇒ `wr_ptr = 0`) | BMEM-05 (every position 0..63), SVA-B9 | Pass; contents not cleared (as Section 6.3 intends) |
| BMEM-03 (`load_done` combinational) | BMEM-02/03, SVA-B3 | Pass |
| BMEM-04 (read delayed by 1; `rd_bias[i] = bias_reg[rd_base + i]`) | BMEM-01, 06, 07, 08, SVA-B4/B5/B8 | Pass for every `rd_base` 0..56 |
| Behaviour: "hold when `rd_en = 0`" | soft check (cocotb + SVA) | Pass; see Q-BMEM-01 |
| Spec 0.5: control flops have an asynchronous reset | BMEM-09 (3 reset styles), SVA-B7 | Pass |
| Spec 0.5: the memory array is not reset | BMEM-10, 13 | Correct: unloaded cells are X (Icarus), old cells remain after reset |

## 3. Coverage

- **Functional (cocotb, 100% at every seed):** C1 7/7; C2 9/9; C3 7/7; C4 64/64; C5 64/64; C6 6/6; C7 3/3; C8 8/8; C9 4/4; C10 1/1; C11 2/2. Verilator bench: 8/8 reset contexts.
- **Code (Verilator, 3 seeds merged, RTL file alone):** line 7/7, branch 8/8, toggle 566/566; **no point left untouched**.
- **Lint (`verilator --lint-only -Wall`):** 1 WIDTHEXPAND warning at `bias_reg[rd_base + i]` (a 32-bit addition; the index can exceed 63 when `rd_base > 56`, see Q-BMEM-03).

## 4. Mutation (33 mutants)

| Group | Result |
| --- | --- |
| `ready_in`, `load_done` (4), write path (5), pointers excluding `ptr_prio_swap` (6), read path (5), `rd_valid` (3), reset (6) | **28/28 caught** in all three modes |
| Caught only by the soft check | `rd_no_hold` (`rd_bias` does not hold when `rd_en = 0`), `rst_rdbias_none` (reset does not clear `rd_bias`): see Q-BMEM-01 |
| Survived, **equivalent within the contract** | `ptr_prio_swap` (swap the priority of `valid_in`/`frame_start`), `rd_bypass_write` (the read sees data being written in the same cycle), `write_blocked_in_reset` (block writes during reset): they differ only in situations the spec does not define and the contract excludes (BMEM-13 describes them) |

Note: `rd_base_align8` (drop the 3 low bits of `rd_base`) is equivalent when `rd_base` is always a multiple of 8 as in real use, but it is caught because REQ-BMEM-04 states the general formula; I count it as caught.

**Mutation score: 28/30 non-equivalent mutants caught by hard checks; 30/30 counting soft checks; 3 equivalent within the contract.**

One bench hole was found thanks to mutation and fixed: `rst_sync_wrptr` (synchronous reset for `wr_ptr`) initially survived in port-only mode because all my reset scenarios held through at least one clock edge, so a synchronous reset also cleared the pointer. I added a short reset pulse scenario lying between two clock edges (BMEM-09); since then the mutant is caught in all three modes.

## 5. What the RTL does that the spec does not state (BMEM-13, descriptive, not bugs)

| # | Situation | Observed behaviour |
| --- | --- | --- |
| a | `frame_start` in the same cycle as `valid_in` | The word is written to the **old** address of the pointer, then the pointer returns to 0 (the word sits in the wrong place, it is not loaded again) |
| b | Read and write to the same address in the same cycle | `rd_bias` receives the **old** value; the cell receives the new value |
| c | Write (`valid_in`) during reset | The data still enters `bias_reg[0]` (the write block has no reset), `wr_ptr` stays 0 |
| d | `rd_base` = 57 … 63 | Lanes with index ≥ 64 read X (Icarus); no blocking or wrap |
| e | A later layer loads only `out_channels` biases (fewer than `tiles × 8`) | The spare lanes of the last tile return the **old** bias of the previous layer (e.g. loading 20 biases: tile 2 lanes 4..7 = 320…323, values from the previous layer) |

## 6. Lessons

- **A bench that passes the first time has no value until mutation proves the checker is alive.** The Verilator bench passed 50 seeds on the first run; only after it caught 28 mutants did I trust it.
- **Mutation found a hole in the bench itself** (short reset pulse). A result like "port-only mode differs from the full mode" is a signal to review the stimulus, not to ignore.
- **Reference "found an unloaded cell"**: using a `None`/"known" flag instead of assuming memory equals 0 keeps the bench from silently accepting undefined behaviour.
- How the input contract is set at the top of the vplan decides which "equivalent" mutants are accepted; it should be written down before running mutation, not after.

## 7. Limitations (stated plainly)

1. **The same author** wrote the golden model, the SVA and read the spec; two independent formulations and per-REQ cross-checking reduce but do not eliminate the risk of a shared misunderstanding.
2. Mutation is 33 hand-written faults, not an automatic tool.
3. Verilator is 2-state: X/Z is checked only on Icarus (BMEM-10).
4. **Only default parameters were checked** (`MAX_COUT = 64`, `COUT_TILE = 8`). The wrapper and bench fix 64/8.
5. Formal has not been run. For `bias_mem`, formal (every written address reads back the last value written at that address) is very feasible and would close the problem over the whole space; worth doing with SymbiYosys.
6. The situation of > 64 words without `last_in` (the 6-bit pointer wraps to 0 by itself, overwriting the first data) was not checked: outside the contract, not yet in BMEM-13.
7. The bench reads the inner level through the hierarchical references `dut.wr_ptr`, `dut.bias_reg`; if renamed, the wrapper/SVA fail to compile (a loud failure).
8. Integration not checked: `rd_base`/`rd_en` from `control_fsm.bias_rd_base`/`bias_rd_en` (REQ-FSM-04), cycle alignment between `bias_mem.rd_valid` and `accumulator_bank.acc_out_valid` (Table 7.2 #30): these belong to `control_fsm` and `conv_accel_top`.

## 8. Open questions

| ID | Content | Status |
| --- | --- | --- |
| Q-BMEM-01 | The spec says "hold when `rd_en = 0`" in the Behaviour part (prose), with no REQ; and says nothing about `rd_bias` after reset. The RTL holds the value and clears it to 0 on reset. Two mutants (`rd_no_hold`, `rst_rdbias_none`) are caught only by the soft check. **The spec owner needs to decide**: promote it to REQ-BMEM-05 or declare it don't-care. Same kind of question as Q-POST-01 and Q-ACC-01. | Open |
| Q-BMEM-02 | **Spare lanes and unloaded cells.** The spec only **recommends** ("should") loading the full `num_cout_tiles × 8` biases with spare lanes equal to 0, and `frame_start` does not clear `bias_reg`. If the host loads only `out_channels` values: (i) the first layer after power-up: the spare lanes of the last tile read X in 4-state simulation; (ii) later layers: the spare lanes carry the old bias of the previous layer (BMEM-13e). That lane is added to `acc = 0` (spare-lane weight is 0 per REQ-SYS-10) so `quant_out` in the spare lane is X or garbage, not 0. Arithmetically harmless if every spare lane is always multiplied by weight 0 in the next layer; but in 4-state simulation `X × 0 = X`, so X may spread through the accumulators of the system bench. **This is reasoning from Verilog semantics, not yet run at system level.** Proposal: change "should" to "shall" (the host loads full tiles, spare lanes equal 0) or zero-fill in the RTL; and mask the spare output lanes in the system bench. | Proposed |
| Q-BMEM-03 | `bias_reg[rd_base + i]` is a 32-bit addition with no guard: `rd_base > 56` reads outside the array (X in simulation, tool-dependent behaviour at synthesis). Safe if `control_fsm` issues only multiples of 8 ≤ 56; confirm when verifying `control_fsm` (REQ-FSM-04). | Open, moved to `control_fsm` |

## 9. Completion criteria

- [x] Golden model self-test passes.
- [x] 13 tests pass 11 cocotb seeds; 50 Verilator seeds; no assertion fired.
- [x] Functional, line, branch, toggle coverage 100%.
- [x] Mutation 28/30 hard-caught, 2 caught only softly (Q-BMEM-01), 3 equivalent within the contract with justification.
- [x] Every REQ-BMEM-01 … 04 and spec 0.5 cross-checked.
- [ ] Q-BMEM-01/02 need spec-owner decisions; Q-BMEM-03 waits for `control_fsm`.

## 10. How to rerun

```bash
scripts/run_bias.sh 11 50                 # self-test + 11 cocotb seeds + 50 Verilator seeds
cd tb/bias_mem && SEED=1 N_RAND=30000 make          # one cocotb seed
SEED=1 PORT_ONLY=1 make                              # port-only
python3 mutation/mutate_bias.py all       # 33 mutants, writes build/mutb/results.json
RTL=/path/to/bias_mem.sv make                        # run on a different RTL
```

Requirements: Icarus 12, Verilator 5.020, `pip install cocotb numpy`.

## 11. File list

`rtl/bias_mem.sv` · `model/bias_model.py`, `model/test_bias_model.py` · `tb/bias_mem/{Makefile, bias_mem_wrap.sv, test_bias.py}` · `tb/bias_mem/sv/{tb_bias.sv, main_cov.cpp}` · `sva/bias_sva.sv` · `mutation/mutate_bias.py` · `scripts/run_bias.sh` · `docs/vplan_bias_mem.md`, `docs/signoff_bias_mem.md`
