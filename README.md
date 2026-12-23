# CONVX: INT8 Conv2D Accelerator Core, with a Complete Verification Environment

CONVX is a small, parameterized **INT8 Conv2D accelerator** written in SystemVerilog, targeting the **ResNet-8 (MLPerf Tiny, CIFAR-10)** workload. It runs one convolution layer per run:

```
MAC  ->  + bias  ->  (+ residual skip, optional)  ->  ReLU (can be bypassed)  ->  requantize to INT8
```

This repository holds the design **and** its verification: a written spec, a verification plan and a sign-off report for every module, a bit-accurate Python golden model, cocotb testbenches, SVA assertions, mutation testing, and a system-level regression that runs all nine ResNet-8 layers through the full top level.

It is a personal learning and portfolio project in RTL design and design verification. It was built with free tools only (Verilator, Icarus Verilog, cocotb, Python).

## Status

| Item | State |
| --- | --- |
| Spec | CONVX Microarchitecture Spec **v4.1** (`docs/spec/`) |
| RTL | 12 modules + `conv_accel_top`, SystemVerilog |
| Module verification | 12 of 12 modules signed off (see [Verification results](#verification-results)) |
| System verification | `conv_accel_top` signed off; bit-exact against the golden model on all 9 ResNet-8 layers |
| Bugs found | 2 (both fixed in `rtl_fix/`, see [Bugs found](#bugs-found-by-verification)) |
| Not done | Synthesis, timing, power/area, FPGA/ASIC flow. All performance numbers are cycle counts, not silicon results. |

## Features

| Parameter | Supported |
| --- | --- |
| Kernel | 1x1, 3x3, 5x5 |
| Stride | 1, 2 |
| Padding | `VALID` or `SAME` |
| Channels (Cin, Cout) | 1 to 64 each |
| Feature map (H, W) | 1 to 256 |
| Data types | INT8 activations and weights, INT32 accumulator and bias |
| Residual skip | Optional per layer (INT8 tensor added before ReLU) |
| ReLU | On by default, can be bypassed per layer |
| Requantization | One power-of-two `requant_shift` per layer, floor rounding |
| Output | INT8, `[0, 127]` with ReLU or `[-128, 127]` when bypassed |

Out of scope: dilation, depthwise/grouped conv, batch > 1, per-channel requantization, pooling and fully-connected layers (done by the host), automatic layer chaining, weight double-buffering. The full list is in Section 1.2 of the spec.

## Architecture

CONVX is an **output-stationary** design built around an **8x8 PE array**: 8 input channels in parallel (rows) by 8 output channels in parallel (columns). The controller issues one tap per cycle. Each accumulator keeps its partial sum while the kernel and input-channel loops run.

```
 host bus --> cfg_reg_block --cfg_*--> (every module that needs configuration)
                  | frame_start --> control_fsm, weight_mem, bias_mem, skip_mem, line_buffer
                  | soft_reset  --> output_fifo
                  ^ busy / done <-- control_fsm

 wload_* --> weight_mem --rd_weight--+
 bload_* --> bias_mem                |             control_fsm
 skip_*  --> skip_mem                |               | tap_rd_en, oy, ox, ky, kx,
 in_*    --> line_buffer --rd_data---+               | cin_tile_cnt, cout_tile_cnt
                                     v               |
                                  pe_array --> adder_tree --> accumulator_bank
                                                                 | acc_out
         bias_mem.rd_bias ---------------------------------------+
         skip_mem.rd_skip ---------------------------------------+
                                                                 v
                                                        post_processing --> output_fifo --> out_*
                                                                                 | ofifo_almost_full
                                                                                 v
                                                                           control_fsm
```

| Module | Role |
| --- | --- |
| `cfg_reg_block` | Register interface (APB-lite style): layer configuration, `START`, `STATUS` |
| `weight_mem` | Weight memory and stream loader (1 600 x 512 bit) |
| `bias_mem` | Bias memory (64 x 32 bit) |
| `skip_mem` | Residual-skip memory, read sequentially (2 048 x 64 bit) |
| `line_buffer` | Keeps the last `K_MAX` = 5 rows and produces the kernel window |
| `control_fsm` | Layer sequencing and tap loop: `cin_tile -> kx -> ky -> cout_tile -> ox -> oy` |
| `pe`, `pe_array` | 8x8 grid of INT8 multipliers |
| `adder_tree` | Sums the 8 PE rows per output column |
| `accumulator_bank` | Accumulates across taps and input-channel tiles |
| `post_processing` | Bias, skip, ReLU, requantize |
| `output_fifo` | 16-deep output FIFO with back-pressure |
| `conv_accel_top` | Integration (41-row wiring table in spec Section 7.2) |

Pipeline latency is fixed (`PIPE_DELAY_TREE` = 5, `PIPE_DELAY_TOTAL` = 9), so control flags travel through plain shift registers and results leave in issue order.

### Target workload: ResNet-8

The nine layers of ResNet-8 map onto the core as nine runs. The numbers below are **ideal cycle counts from the spec's formulas**. The measured system-level figure is in the verification results.

| Layer group | Runs | MACs | Ideal cycles |
| --- | --- | --- | --- |
| conv1 (3 to 16) | 1 | 442 368 | 18 432 |
| Stack 1 (16 to 16) | 2 | 4 718 592 | 73 728 |
| Stack 2 (16 to 32, 32 to 32, 1x1 shortcut) | 3 | 3 670 016 | 57 344 |
| Stack 3 (32 to 64, 64 to 64, 1x1 shortcut) | 3 | 3 670 016 | 57 344 |
| **Total** | **9** | **12 500 992** | **206 848 (94.4% PE utilization)** |

Only conv1 under-uses the array (Cin = 3, so 37.5%). At 100 MHz (an assumption, nothing has been synthesized) one inference would take about 2.07 ms.

## Repository layout

```
.
├── docs/
│   ├── spec/        CONVX Microarchitecture Spec v4.0
│   ├── vplan/       verification plan per module (requirements -> tests -> coverage)
│   ├── signoff/     sign-off report per module + system level
│   └── bug/         bug reports (BUG-ACC-01, BUG-LBUF-01)
├── rtl/             module RTL as verified at module level (original, unmodified)
├── rtl_fix/         fixed versions: accumulator_bank, control_fsm
├── rtl_top/         RTL set used for the system-level bench, incl. conv_accel_top
├── model/           bit-accurate Python golden models + self-tests
├── tb/              cocotb testbenches (one directory per module, plus tb/top)
├── sva/             SystemVerilog assertions bound to the modules
├── mutation/        mutation scripts (inject RTL faults, check the bench catches them)
├── scripts/         regression, coverage and run scripts
└── LICENSE          MIT
```

`rtl/` deliberately keeps the original RTL **including the bugs found**, so that the bug reports stay reproducible. Use `rtl_fix/` or `rtl_top/` for correct behaviour.

## Verification approach

1. **Spec first.** Every requirement has an ID (`REQ-<MODULE>-<NN>`). Open risks are tracked as `OI-<NN>`, design decisions as `DR-<NN>`.
2. **Verification plan per module** (`docs/vplan/`): input contract, requirement-to-test traceability, coverage goals.
3. **Golden model** (`model/`): written from the spec, not from the RTL, and self-checked against nested-loop and NumPy references before it is used as the reference.
4. **Constrained-random cocotb tests** with a scoreboard against the golden model, several seeds per run, plus directed corner cases.
5. **Functional coverage** (bins defined in the plan) and **code coverage** (Verilator).
6. **SVA** for protocol and invariant checks.
7. **Mutation testing**: faults are injected into the RTL and the bench must catch them. Surviving mutants are reviewed one by one and justified as equivalent or turned into new tests.
8. **Sign-off report** per module: what was run, what passed, what is not covered, and open questions for the spec owner.

## Verification results

All figures below come from the sign-off reports in `docs/signoff/`.

| Module | Result | Mutation |
| --- | --- | --- |
| `pe` | Passed | 8/8 |
| `pe_array` | Passed | 9/9 (1 equivalent survivor justified) |
| `adder_tree` | Passed | 13/13 |
| `accumulator_bank` | **Failed on original RTL** (BUG-ACC-01); passes with fix | 12/12 |
| `post_processing` | Passed | see report |
| `bias_mem`, `weight_mem`, `skip_mem` | Passed | see reports |
| `cfg_reg_block` | Passed | see report |
| `control_fsm` | Passed; later re-run against the OI-02 fix | see reports |
| `output_fifo` | Passed; `almost_full` margin measured as exactly 0 | see report |
| `line_buffer` | **Failed for K = 1** (BUG-LBUF-01 = OI-02); K = 3, 5 pass | see report |
| `conv_accel_top` | **Passed**: 41/41 wiring rows, 15 tests x 5 seeds, functional coverage 100% | 66/71 caught, 5 equivalent |

**System level (`FIX=1`, fixed `control_fsm`):** all 9 ResNet-8 runs are bit-exact against the golden model, 206 848 taps in **217 778 cycles** (5.3% above the ideal count, including weight, bias and skip loading and row-loading stalls).

## Bugs found by verification

| ID | Where | Effect | Status |
| --- | --- | --- | --- |
| [BUG-ACC-01](docs/bug/bug_ACC-01.md) | `accumulator_bank` | An unsized `'0` literal makes the accumulate expression unsigned, so `tree_in` is zero-extended instead of sign-extended. Each negative non-final tap adds an extra 2^20. High severity: it corrupts every real layer with negative products. | Fixed in `rtl_fix/accumulator_bank_fixed.sv` |
| [BUG-LBUF-01](docs/bug/bug_LBUF-01.md) (= OI-02) | `line_buffer` / `control_fsm` | With K = 1, the first tap of a new output row can read a row that is not loaded yet. Two ResNet-8 layers (the 1x1 shortcuts) come out wrong by 15 and 7 words. | Fixed with one wait cycle in `rtl_fix/control_fsm_fixed.sv`; confirmed at module and system level |

Known remaining risks (for example the zero safety margin of `output_fifo.almost_full`, and writable configuration registers while busy) are tracked as `OI-xx` in Section 9 of the spec and in the sign-off reports.

## Running the tests

### Requirements

- Python 3.10+ with `numpy`
- [cocotb](https://www.cocotb.org/) 2.x
- **Verilator 5.036 or newer** for the system-level bench (cocotb 2.x needs it)
- Icarus Verilog 12 for most of the module-level benches

```bash
pip install numpy cocotb==2.0.1 verilator
# the pip wheel puts the binary under site-packages/verilator/bin: add it to PATH
# (and set VERILATOR_ROOT to the parent of that bin directory if the build cannot find its headers)
```

### Golden-model self-tests

```bash
cd model
for t in test_*_model.py; do python3 "$t"; done
```

### System-level regression (`conv_accel_top`)

```bash
cd tb/top
FIX=1 SEED=1 N_LAYERS=10 make          # fixed control_fsm: expect TESTS=15 PASS=15
FIX=0 SEED=1 N_LAYERS=10 make          # original control_fsm: OI-02 reproduced on K = 1
RESNET=1 FIX=1 SEED=1 make             # all 9 ResNet-8 runs
```

`scripts/run_top.sh [num_seeds]` runs the whole sequence. It sources `scripts/env_vl548.sh`, which holds author-specific paths (`/opt/vl`, `/opt/vlbin`). Edit that file, or put your own Verilator 5.036+ on `PATH` instead.

### Module-level benches

Each directory in `tb/` has its own `Makefile`. Run `make` inside it, for example `cd tb/pe && make`. To run a bench against the fixed RTL, override the source path, for example:

```bash
cd tb/accumulator_bank
ACC_RTL=$PWD/../../rtl_fix/accumulator_bank_fixed.sv SEED=1 make
```

Multi-seed regressions: `scripts/regress_pe.sh`, `regress_pea.sh`, `regress_tree.sh`, `regress_acc.sh`. Per-module run scripts are `scripts/run_<module>.sh`. Mutation: `python3 mutation/mutate_top.py` (and the other `mutation/*.py`).

## Known limitations

- **Simulation only.** There are no synthesis, timing, area or power results yet.
- The 3-input adder in the post-processing stage (`OI-14`) has not been timing-checked, because simulation cannot answer that question.
- The host must follow the contract in spec Section 1.3 and 7.3 (load order, no configuration writes while busy, no `START` while busy). Behavior outside it is undefined and is not tested.
- The spec header still says `conv_accel_top` has no RTL. The RTL now exists in `rtl_top/` and is signed off, so that line should be read as outdated.
- Requantization uses a power-of-two shift with floor rounding, so results are **not** bit-exact against a TFLite reference. The golden model in `model/` is the reference.

## Documentation map

| Document | Content |
| --- | --- |
| `docs/spec/CONVX Microarchitecture Spec v4.0.md` | Full microarchitecture: requirements, timing, module specs, integration, open items |
| `docs/vplan/vplan_<module>.md` | What is verified and how, per module |
| `docs/signoff/signoff_<module>.md` | Results, coverage, mutation, open questions, how to reproduce |
| `docs/bug/bug_*.md` | Reproduction and root cause of each bug |

## License

MIT, see [LICENSE](LICENSE).
