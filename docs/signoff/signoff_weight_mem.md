# Sign-off report for module `weight_mem` (v4.0)

| Item | Content |
| --- | --- |
| Module | `weight_mem` (`rtl/weight_mem.sv`, RTL in the project, **not modified**; copied verbatim from the version in the project) |
| Spec | CONVX v4.0 (Draft) Sections 6.2, 2.3, 2.4, 0.5; REQ-WMEM-01 … 05 |
| Test plan | `docs/vplan_weight_mem.md` (v1.0) |
| Date | 2026-12-03 |
| Tools | Icarus 12 + cocotb 2.1 (4-state); Verilator 5.020 (SVA, coverage); Python 3.13 |
| **Conclusion** | **PASSED within the input contract in vplan Section 1, default parameter configuration. No bug found.** There are 3 questions/notes for the spec owner (Section 8), none blocking sign-off. |

## 1. Run results

| Item | Result |
| --- | --- |
| Golden model self-test | PASS: address formula == load order over 45 360 taps (every K × num_cin_tiles × num_cout_tiles); register model == spec model over 300 sequences, 14 080 reads |
| cocotb (Icarus), 14 tests | **11/11 seeds PASS 14/14**; each seed ≈ 98 000 cycles, 53 500 writes, 32 400 reads; 0 soft warnings |
| Port-only mode (cocotb) | PASS 14/14 (seed 1) |
| Verilator + SVA | **25/25 seeds PASS** × 100 000 cycles: 1 915 710 writes, 189 136 reads, 2 482 resets (2 styles), 7 736 `frame_start` in the same cycle as a read, 815 reads at address 1599, ≈ 2.5 million cycle-by-cycle comparisons, 600 full scans of all 1600 cells, 0 assertions fired, 0 soft-check violations |

The two environments use two independently written references (Python; SV with a "loaded" flag) and reach the same conclusion.

## 2. Cross-check against the spec

| REQ / clause | Checked by | Result |
| --- | --- | --- |
| WMEM-01 (`ready_in` = 1; write at the right `wr_ptr`, increment, return to 0 after `last_in`) | WMEM-01, 02, 03, 08, 11, SVA-W1/W5/W8 | Pass (the pointer goes through 0 … 1599, 20 different load lengths) |
| WMEM-02 (`frame_start` sets `wr_ptr` to 0, latches cfg; the read address uses the latched values) | WMEM-04, 05, SVA-W2/W6/W11 | Pass; contents not cleared; cfg in other cycles (garbage, out of contract, X) has no effect; `frame_start` in the same cycle as a read uses the old cfg |
| WMEM-03 (`load_done` combinational) | WMEM-02, SVA-W3 | Pass |
| WMEM-04 (read delayed by 1; `rd_weight = mem[weight_addr]`) | WMEM-01, 05, 06, 12, SVA-W4/W7/W10 | Pass for all 24 combinations (K, num_cin_tiles) and 1600 addresses; words read match words loaded in traversal order cout_tile→ky→kx→cin_tile (Section 2.3) |
| WMEM-05 (`rd_weight[i][j]` at bit `[(8i+j)*8 +: 8]`) | WMEM-07, 08 | Pass (64 lanes, negative bytes, one lane at a time) |
| Largest address 1599, `ADDR_W = 11` | WMEM-01, 05, 12, SVA-W2 | Pass |
| Spec 0.5: control flops reset asynchronously; the memory array is not reset | WMEM-09 (3 reset styles), WMEM-10, SVA-W9 | Pass; unloaded cells are X on Icarus, contents survive reset |
| Behaviour: "hold when `rd_en = 0`" | soft check | Pass; see Q-WMEM-01 |

## 3. Coverage

- **Functional (cocotb, 100% at every seed):** C1 7/7; C2 24/24; C3 5/5; C4 1600/1600; C5 1600/1600; C6 6/6; C7 3/3; C8 8/8; C9 5/5; C10 1/1; C11 2/2; C12 35/35; C13 16/16; C14 2/2; C15 3/3.
- **Code (Verilator, 3 seeds merged, `weight_mem.sv` alone):** line 8/8, branch 10/10, toggle 58/58 (the `mem` array has no toggle coverage in Verilator; memory contents are checked by direct comparison).
- **Lint (`verilator --lint-only -Wall`):** clean, no warnings (the RTL uses explicit 32-bit casts).

## 4. Mutation (58 mutants)

| Group | Result |
| --- | --- |
| Every non-equivalent mutant except the groups below | **48/48 caught in all three modes** (full cocotb, port-only cocotb, Verilator) |
| `depth_1599` | Caught by cocotb (both modes); in Verilator it is caught at compile time (array size mismatch with the SVA ports), not by data comparison |
| `rst_kernel_none`, `rst_ncin_none`, `rst_sync_latch` (reset does not clear / synchronous reset for the latched cfg) | Caught by **internal** checks (full cocotb, Verilator); **not observable at the ports** because the contract requires `frame_start` before any read after reset: see Section 5 |
| Caught only by the soft check | `rd_no_hold` (`rd_weight` does not hold when `rd_en = 0`), `rst_rddata_none` (reset does not clear `rd_weight`): see Q-WMEM-01 |
| Survived, **equivalent within the contract** | `ptr_prio_swap` (swap the priority of `valid_in`/`frame_start`), `latch_with_valid_gate` (block cfg latching when `valid_in`), `rd_bypass_write` (the read sees data being written), `write_blocked_in_reset` (block writes during reset): differ only in situations the contract excludes (WMEM-13 describes them) |

**Mutation score: 52/54 non-equivalent mutants caught by hard checks; 54/54 counting soft checks; 4 equivalent within the contract.**

Two bench holes found by running mutation, both fixed:
- **The Verilator random bench never loaded more than 1024 words in a row**, so the mutant `ptr_wrap1024` (pointer wraps at 1024) survived in Verilator even though cocotb caught it. I added a "long load" phase (the probability of `last_in` varies by phase; one phase has `last_in` only at word 1600, with no reset/`frame_start` in between). **All 58 mutants** were rerun with the new bench: the mutant is caught.
- Speed: a flat 819 200-bit bus for reading memory made Icarus recompute the whole bus on every write (77 s → 2 s per test after switching to reading cell by cell through cocotb's hierarchical handles). This is a tool issue; it does not change the scope of checking.

## 5. What the RTL does that the spec does not state (WMEM-13, descriptive, not bugs)

| # | Situation | Observed behaviour |
| --- | --- | --- |
| a | `frame_start` in the same cycle as `valid_in` | The word is written to the **old** address of the pointer, then the pointer returns to 0 (e.g. ptr = 3: the word goes to address 3) |
| b | Read and write to the same address in the same cycle | `rd_weight` receives the **old** value; the cell receives the new value |
| c | Write (`valid_in`) during reset | The data still enters `mem[0]` (the write block has no reset), `wr_ptr` stays 0 |
| d | Read right after reset, before `frame_start` | `kernel_size = 0`, `num_cin_tiles = 0` so address = `cin_tile_cnt` (e.g. 2): no error, only meaningless |
| e | Read an unloaded address | Returns X (Icarus) |
| f | Tap outside K (`ky = kx = 7`, K = 5, `ct = 7`) | `rd_addr` = 1743 ≥ 1600, `rd_weight` = X; no blocking or wrap |
| g | Load 1605 words without `last_in` | `wr_ptr` runs up to 1605 (the 11-bit pointer wraps to 0 only at 2048); words at addresses ≥ 1600 are dropped; no error flag |

Note on reset of the latched cfg: within the contract (`frame_start` is required before reading), resetting `kernel_size` / `num_cin_tiles` is not observable at the ports. Spec 0.5 still requires control flops to have a reset, and the bench checks it by internal access; if these two flops lose their reset later to save area, only the internal check would notice, the port check would not.

## 6. Lessons

- **Test "which tap gives which word" by traversal order, not by formula.** The scoreboard uses the Section 2.3 formula (the same formula as the RTL), so if the spec and the RTL are both wrong, both are wrong together. I added a second checking path: the word read must equal the word loaded at position p of the nested traversal cout_tile→ky→kx→cin_tile, computed independently without the formula. Only when two independent paths agree is the formula trustworthy.
- **Mutation again found a bench hole** (long load); two benches both passing does not mean they are equally strong.
- **Measure before optimising:** the bench was slow because of how we observe (flat bus), not because of the RTL.
- **Garbage cfg in every non-frame_start cycle** (including X and out-of-contract values) is the cheapest way to catch the mutants "latch cfg every cycle" or "use unlatched cfg".

## 7. Limitations (stated plainly)

1. **The same author** wrote the golden model, the SVA and read the spec; two independent models and checking by traversal order reduce but do not eliminate the risk of a shared misunderstanding.
2. Mutation is 58 hand-written faults, not an automatic tool.
3. Verilator is 2-state: X/Z is checked only on Icarus (WMEM-10).
4. **Only default parameters were checked** (`K_MAX = 5`, 64/64, 8×8 tile). The wrapper and bench are fixed accordingly.
5. Formal has not been run. For `weight_mem`, a formal property (the read address always equals the formula; the word read equals the last word written to that address) is feasible and would close the problem over the whole space, but the 1600 × 512-bit array is large for SymbiYosys; use a shrunken model (`K_MAX = 3`, `MAX_CIN = 16`).
6. The bench reads the inner level through hierarchical references (`dut.wr_ptr`, `dut.mem`, `dut.kernel_size`, `dut.num_cin_tiles`, `dut.rd_addr`); if renamed, the wrapper/SVA fail to compile (a loud failure, not a silent one).
7. Integration not checked: `rd_en`/`cout_tile_cnt`/`ky`/`kx`/`cin_tile_cnt` from `control_fsm`; the AND of `weight_mem.rd_valid` with `line_buffer.buf_rd_valid` (Table 7.2 #24); `cfg_kernel_size` is read directly in `control_fsm` while `weight_mem` uses the latched copy (see Q-WMEM-03). These belong to `control_fsm` and `conv_accel_top`.

## 8. Open questions

| ID | Content | Status |
| --- | --- | --- |
| Q-WMEM-01 | The spec says "hold when `rd_en = 0`" in the Behaviour part (prose), with no REQ; and says nothing about `rd_weight` after reset. The RTL holds the value and clears it to 0 on reset. Two mutants (`rd_no_hold`, `rst_rddata_none`) are caught only by the soft check. **The spec owner needs to decide**: promote it to REQ-WMEM-06 or declare it don't-care. Same kind as Q-BMEM-01, Q-POST-01, Q-ACC-01. | Open |
| Q-WMEM-02 | **There is no memory overflow check.** The write pointer is 11 bits wide but `DEPTH = 1600`: loading > 1600 words without `last_in` silently drops the extra words (WMEM-13g), and a wrong tap (address ≥ 1600) reads X (WMEM-13f). Safe when the host obeys `num_cout_tiles × K² × num_cin_tiles ≤ 1600` (always true within the Section 1.1 scope) and `cfg_error` blocks wrong configurations; when verifying `cfg_reg_block`, confirm that every valid configuration gives `K² × num_cin_tiles × num_cout_tiles ≤ 1600`. | Open, moved to `cfg_reg_block` |
| Q-WMEM-03 | **Two cfg sources fall out of sync when cfg is written while running (related to OI-04).** `weight_mem` latches `kernel_size`, `num_cin_tiles` at `frame_start`, while `control_fsm` reads `cfg_kernel_size`, `cfg_num_cin_tiles` directly throughout `S_RUN`. If the host overwrites cfg while `BUSY = 1`, the FSM counters follow the new cfg while the addresses in `weight_mem` follow the old cfg: an unreported error. Not run at system level; check when verifying `control_fsm`/`conv_accel_top`. | Open, moved to `control_fsm` |

## 9. Completion criteria

- [x] Golden model self-test passes.
- [x] 14 tests pass 11 cocotb seeds; 25 Verilator seeds; no assertion fired.
- [x] Functional, line, branch, toggle coverage 100%.
- [x] Mutation 52/54 hard-caught, 2 caught only softly (Q-WMEM-01), 4 equivalent within the contract with justification.
- [x] Every REQ-WMEM-01 … 05 and spec 0.5 cross-checked.
- [ ] Q-WMEM-01 needs a spec-owner decision; Q-WMEM-02 waits for `cfg_reg_block`; Q-WMEM-03 waits for `control_fsm`.

## 10. How to rerun

```bash
scripts/run_weight.sh 11 25               # self-test + 11 cocotb seeds + 25 Verilator seeds
cd tb/weight_mem && SEED=1 N_RAND=30000 make         # one cocotb seed
SEED=1 PORT_ONLY=1 make                              # port-only
python3 mutation/mutate_weight.py all     # 58 mutants, writes build/mutw/results.json
RTL=/path/to/weight_mem.sv make                      # run on a different RTL
```

Requirements: Icarus 12, Verilator 5.020, `pip install cocotb numpy`. The default Verilator build takes ≈ 6 minutes because of the 1600 × 512-bit array; the script uses `-O0` (≈ 20 s).

## 11. File list

`rtl/weight_mem.sv` · `model/weight_model.py`, `model/test_weight_model.py` · `tb/weight_mem/{Makefile, weight_mem_wrap.sv, test_weight.py}` · `tb/weight_mem/sv/{tb_weight.sv, main_cov.cpp}` · `sva/weight_sva.sv` · `mutation/mutate_weight.py` · `scripts/run_weight.sh` · `docs/vplan_weight_mem.md`, `docs/signoff_weight_mem.md`
