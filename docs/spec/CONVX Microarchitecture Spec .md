# CONVX — Microarchitecture Specification

| Item | Content |
| --- | --- |
| Document | CONVX-UARCH-SPEC |
| Title | Conv2D Accelerator Core (CONVX): Microarchitecture Specification |
| Version | **4.1** |
| Status | Issued for review |
| Date | 2026-12-23 |
| Owner | dangminh6568 |
| Target workload | ResNet-8 (MLPerf Tiny, CIFAR-10): Sections 1.4 and 7.4 |
| Scope | 12 functional modules (`cfg_reg_block`, `weight_mem`, `bias_mem`, `skip_mem`, `line_buffer`, `pe`, `pe_array`, `adder_tree`, `accumulator_bank`, `post_processing`, `output_fifo`, `control_fsm`) integrated by `conv_accel_top` (Section 7) |
| Related documents | Verification plans: `docs/vplan/`. Sign-off reports: `docs/signoff/` |

## Revision history

| Version | Date | Description |
| --- | --- | --- |
| 3.0 | n/a | Initial specification: 11 modules, Cin and Cout up to 32, 256-bit input pixel. |
| 4.0 | 2026-11-24 | Added `skip_mem` and the residual skip, ReLU bypass, Cin and Cout up to 64, 512-bit input pixel, signed output, the `conv_accel_top` integration (Section 7) and the ResNet-8 mapping (Section 7.4). Summary of changes: Appendix A. |
| 4.1 | 2026-12-23 | Rewritten as a baseline specification (change tags and version-delta wording removed). Added REQ-FSM-10 (one settling cycle after every change of `oy`) and updated REQ-FSM-01, 02, 05; updated REQ-LBUF-06, 07 and REQ-SKIP-06; REQ-CFG-06 and 07 now include two further configuration errors (`VALID` image smaller than the kernel, skip capacity). Data outputs are defined as meaningful only when the matching valid flag is 1 (REQ-PE-02, 03, REQ-TREE-03, REQ-ACC-02, REQ-OFIFO-06 and Sections 6.2, 6.3, 6.9, 6.10, 6.12). REQ-SYS-15 withdrawn (Reserved). Section 9 reorganised as design limitations and host obligations. Sections 0.5 (reset values), 0.6 (references) and 0.7 (definitions) added. Appendix of verification points removed. |

## Table of contents

0. Document conventions
1. Overview and scope (1.1 – 1.4)
2. Architecture
3. Parameterization
4. Data formats and arithmetic (4.1 – 4.5)
5. Timing and pipeline
6. Module specifications (6.1 – 6.12)
7. Top-level integration (`conv_accel_top`), control flow and ResNet-8 mapping
8. Cycle-by-cycle example
9. Design limitations and host obligations
- Appendix A: Changes relative to v3.0 (informative)

---

## 0. Document conventions

### 0.1 Keywords

| Word | Meaning |
| --- | --- |
| **shall**, **shall not** | Mandatory, verifiable requirement. Violation is a defect. |
| **should** | Recommendation. Functionality remains correct if not followed, but with risk or inefficiency. |
| **may** | Optional. |

### 0.2 Identifiers

- **`REQ-<MOD>-<NN>`**: one requirement, one verifiable sentence. `<MOD>` is one of `SYS`, `CFG`, `WMEM`, `BMEM`, `SKIP`, `LBUF`, `PE`, `PEA`, `TREE`, `ACC`, `POST`, `OFIFO`, `FSM`. Requirement IDs are stable across revisions; a withdrawn requirement keeps its ID and is marked Reserved.
- **`OI-<NN>`**: one design limitation, host obligation or pending analysis item, located only in Section 9. Other sections only reference it and do not restate it.
- **`DR-<NN>`**: one design decision with rationale, located only in Section 1.4.5.
- **`QC-<NN>`**: one constraint on the software-side quantization model, located only in Section 4.5.

### 0.3 Timing conventions

- **Cycle N** is the clock cycle in which a signal is *visible* (stable value before the next rising edge).
- A signal is **sampled** by the DUT at the rising edge that ends cycle N.
- **Latency L** of a block = number of flop stages from input to output. An input valid in cycle N gives an output valid in cycle N+L.
- **Pulse** = a 1-cycle signal.
- **Combinational** = no flop between input and output.

### 0.4 Naming and packing conventions

- Ports of sub-modules are named by **role**: `valid_in`, `ready_in`, `data_in`, `last_in`, `load_done`, `rd_en`, `rd_valid`. Stream-specific prefixes (`wload_*`, `bload_*`, `skip_*`, `in_*`, `out_*`, `cfg_*`) appear only at top level.
- Suffix `_q` is a flop value, `_d` is the next value.
- Multi-lane arrays: **lane 0 is the least significant bits** when packed into a vector.
- All numeric data is **signed, two's complement** unless stated otherwise.

### 0.5 Clock and reset

- A single clock `clk`, rising edge.
- Reset `rst_n` is **asynchronous, active low**. All control flops have a reset. The data memory arrays (`weight_mem.mem`, `bias_mem.bias_reg`, `skip_mem.mem`, `line_buffer.row_buf`) have **no** reset; their content is undefined (may be X in simulation) until loaded.
- The external agent **shall** release `rst_n` synchronously with `clk` (REQ-SYS-04).

**Reset values.**

| Element | Value after reset |
| --- | --- |
| Every configuration field of `cfg_reg_block`, including `POST_CFG` | 0 (hence `cfg_error = 1`, ReLU on, no skip) |
| `STATUS.DONE` | 0 |
| `control_fsm` | State `S_IDLE`; `busy = 0`, `done = 0`; all counters and delay lines 0 |
| Every valid flag (`rd_valid`, `buf_rd_valid`, `valid_out`, `tree_out_valid`, `acc_out_valid`, `quant_valid_out`) | 0 |
| Write and read pointers, `written_row`, `output_fifo.count`, `ofifo_overflow` | 0 |
| Data outputs (`rd_weight`, `rd_bias`, `rd_skip`, `rd_data`, `product_out`, `tree_out`, `acc_out`, `quant_out`, `data_out`) and every memory array | Not specified. Data outputs are meaningful only when the matching valid flag is 1. |

### 0.6 References

| Ref | Document |
| --- | --- |
| [1] | C. Banbury et al., "MLPerf Tiny Benchmark", NeurIPS 2021, Datasets and Benchmarks Track. Source of the target workload (ResNet-8, CIFAR-10). |
| [2] | K. He et al., "Deep Residual Learning for Image Recognition", CVPR 2016. |
| [3] | A. Krizhevsky, "Learning Multiple Layers of Features from Tiny Images", 2009 (CIFAR-10). |
| [4] | AMBA APB Protocol Specification, Arm. The register interface of Section 6.1 follows it, without wait states. |
| [5] | IEEE Std 1800, SystemVerilog. |

### 0.7 Definitions and abbreviations

| Term | Meaning |
| --- | --- |
| Tap | One `(ky, kx, cin_tile)` tuple of a group; the issue unit of `control_fsm`, 1 tap per cycle |
| Group | All the taps of one `(oy, ox, cout_tile)` tuple, producing exactly one output word |
| Tile | A group of 8 channels. `cin_tile` is a group of input channels, `cout_tile` a group of output channels |
| Lane | One position in an 8-element vector (one channel within a tile) |
| Frame / layer | One run from `START` to `DONE` |
| Run | One layer execution in the ResNet-8 sequence (Section 7.4), numbered 1 … 9 |
| Skip | An INT8 tensor of the same size as the output, added to the accumulator before ReLU (residual) |
| Shortcut (`sc`) | The 1×1 stride-2 conv on the skip branch of ResNet, with no ReLU |
| Stall | `control_fsm` stops issuing new taps |
| Bubble | A cycle with no valid data in the pipeline because of a stall |
| Drain | Waiting for the pipeline to empty after the last tap (`S_DRAIN`) |
| Golden model | A reference model written independently of the RTL, used to compare results |
| QC | A constraint on the software-side quantization model (Section 4.5) |
| DR | A design decision with its rationale (Section 1.4.5) |
| OI | A design limitation, host obligation or pending analysis item (Section 9) |

---

## 1. Overview and scope

CONVX is an accelerator performing INT8-quantized Conv2D for **one layer per run**: `MAC → add bias → (add skip, optional) → ReLU (can be bypassed) → requantize`.

### 1.1 Supported scope (Scope Lock)

| Parameter | Supported value |
| --- | --- |
| Kernel size (K) | 1×1, 3×3, 5×5 (5×5 only when `K_MAX = 5`, Section 3.1) |
| Stride | 1, 2 |
| Padding | `VALID` (no padding), `SAME` (zero-pad so that `out = ceil(in/stride)`) |
| Input channels (Cin) | 1 – **64** |
| Output channels (Cout) | 1 – **64** |
| Feature map H, W | 1 – 256 (for `VALID` also `H ≥ K` and `W ≥ K`, enforced by `cfg_error`, REQ-CFG-06) |
| Activation, weight | INT8 |
| Accumulator, bias | INT32 |
| Residual skip | Optional per layer: an INT8 tensor of the same size as the output, added to the accumulator before ReLU (Section 4.2) |
| ReLU | On by default; can be bypassed per layer (`relu_bypass`) |
| Output | INT8: **[0, 127]** when ReLU is on; **[−128, 127]** when ReLU is bypassed (Section 4.4) |

### 1.2 Out of scope

Dilation; grouped/depthwise convolution; batch larger than 1; non-square kernels; kernel or stride outside Table 1.1; Cin or Cout larger than 64; data types other than INT8; non-zero zero-point (QC-01); per-channel requantization (there is only **one** `requant_shift` for the whole layer); round-to-nearest (floor only, Section 4.4); automatic chaining of multiple layers (the host orchestrates layer by layer, Section 7.4); weight double-buffering; pooling, fully-connected, concat and every element-wise addition other than skip (done by the host).

### 1.3 System-level requirements

| ID | Requirement |
| --- | --- |
| REQ-SYS-01 | For every run, every output element `(oy, ox, cout)` **shall** equal `quantize( Σ act × weight + bias[cout] + skip_term )` per Section 2.2 and Section 4.2, bit-exact, where `skip_term = 0` when `skip_en = 0`. |
| REQ-SYS-02 | Outputs **shall** appear in the loop order of Section 2.2, exactly one word per `(oy, ox, cout_tile)` (Section 2.4). |
| REQ-SYS-03 | Behavior outside Section 1.1 is **undefined**, except for configuration errors detected by `cfg_error` (REQ-CFG-06). |
| REQ-SYS-04 | The external agent **shall** release `rst_n` synchronously with `clk`. |
| REQ-SYS-05 | The host **shall only** write `CTRL.START` when `STATUS.BUSY = 0`; if a previous run exists it **shall** have seen `STATUS.DONE = 1` (OI-03). |
| REQ-SYS-06 | The host **shall not** write configuration registers (Section 6.1, including `POST_CFG`) while `STATUS.BUSY = 1` (OI-04). |
| REQ-SYS-07 | `requant_shift` **shall** remain unchanged from the `START` write until `DONE` (a consequence of REQ-SYS-06, stated separately because it is read at the last pipeline stage, Section 6.9). This also applies to `relu_bypass`, `skip_en`, `skip_shift`, because they are read at stages of `post_processing`; `skip_en` is additionally read in `control_fsm` and at the `rd_en` gate of `skip_mem`. |
| REQ-SYS-08 | The host **shall** follow the load order of Section 7.3: weight first, then bias, then skip (only when `skip_en = 1`); pixels are independent; no loading before `START` is written (OI-06, OI-17). |
| REQ-SYS-09 | In valid operation, `output_fifo.ofifo_overflow` **shall** always be 0 (OI-07). |
| REQ-SYS-10 | Software **shall** zero-pad the spare lanes of weight, bias, skip and activation when `in_channels` or `out_channels` is not divisible by 8 (Section 2.4). |
| REQ-SYS-13 | When `skip_en = 1`, the host **shall** load exactly `out_h × out_w × num_cout_tiles` words into `skip_mem`, in the exact order of the layer's output words (Section 2.4), with spare lanes equal to 0 (a layer whose skip word count would exceed `SKIP_DEPTH` is rejected by `cfg_error`, REQ-CFG-06; OI-17). |
| REQ-SYS-14 | When `skip_en = 0`, the host **shall not** load skip data; if it does, the data is ignored and **shall not** affect the result. |
| REQ-SYS-15 | Reserved (withdrawn in v4.1). |

### 1.4 Design rationale

This section explains the design choices using a concrete workload. All figures are **analytical results** computed from the formulas of Section 5.6; they do not account for `output_fifo` stalls, and row-loading stalls (OI-12) are only estimated, in Table 1.4.2b.

#### 1.4.1 Target workload

ResNet-8 as in the MLPerf Tiny benchmark [1] (CIFAR-10, 32×32×3), using the structure: 3×3 conv (3→16); three residual stacks with 16, 32, 64 channels, stacks 2 and 3 with stride 2 and a 1×1 shortcut conv without ReLU; 8×8 average pool; 10-class fully-connected. The exact structure **must be re-checked against the specific model** before being used as an acceptance baseline (OI-16). Batch Norm is folded into weight and bias before quantization (QC-03). Average pool and fully-connected are done by the host (Section 1.2).

#### 1.4.2 Per-layer analysis (8×8 tile)

Ideal cycles = `out_h × out_w × num_cout_tiles × K² × num_cin_tiles`. Utilization = `MAC / (cycles × 64)`.

| Run | Layer | K | Stride | Cin→Cout | Output | MAC | Weight words | Output words | Ideal cycles | Utilization |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | conv1 | 3 | 1 | 3→16 | 32×32 | 442 368 | 18 | 2 048 | 18 432 | **37.5%** |
| 2 | S1.a | 3 | 1 | 16→16 | 32×32 | 2 359 296 | 36 | 2 048 | 36 864 | 100% |
| 3 | S1.b (skip) | 3 | 1 | 16→16 | 32×32 | 2 359 296 | 36 | 2 048 | 36 864 | 100% |
| 4 | S2.sc | 1 | 2 | 16→32 | 16×16 | 131 072 | 8 | 1 024 | 2 048 | 100% |
| 5 | S2.a | 3 | 2 | 16→32 | 16×16 | 1 179 648 | 72 | 1 024 | 18 432 | 100% |
| 6 | S2.b (skip) | 3 | 1 | 32→32 | 16×16 | 2 359 296 | 144 | 1 024 | 36 864 | 100% |
| 7 | S3.sc | 1 | 2 | 32→64 | 8×8 | 131 072 | 32 | 512 | 2 048 | 100% |
| 8 | S3.a | 3 | 2 | 32→64 | 8×8 | 1 179 648 | 288 | 512 | 18 432 | 100% |
| 9 | S3.b (skip) | 3 | 1 | 64→64 | 8×8 | 2 359 296 | 576 | 512 | 36 864 | 100% |
| | **Total** | | | | | **12 500 992** | **1 210** | | **206 848** | **94.4%** |

Remarks: (a) only conv1 (Cin = 3) wastes PEs, as predicted in Section 5.6; (b) the largest layer needs 576 weight words (S3.b), and the largest skip needs 2 048 words (S1.b); (c) runs 4 and 7 have K = 1 and therefore depend on the settling cycle after every change of `oy` (REQ-FSM-10); each group of these two runs has 2 or 4 taps, so they are not the worst case of 1 tap in OI-07; (d) the ideal time for one inference is 206 848 cycles plus 159 settling cycles (Σ(out_h − 1), REQ-FSM-10), about 2.07 ms at 100 MHz (the clock is only an assumption, there are no synthesis results); (e) loading weights totals 1 210 words, about 0.6% of the cycles; (f) row-loading cost is uneven across layers, see the table below.

**Table 1.4.2b: row-loading cost estimate (OI-12).** Assumptions: the host supplies 1 pixel per cycle, loading and computing do not overlap, each output row needs an extra `stride × in_width` cycles of loading, the initial loading of the first `K` rows is ignored. Analytical estimate.

| Run | Layer | Compute cycles per output row | Load cycles per output row | Ratio | Extra cycles (`out_h ×` load cycles) |
| --- | --- | --- | --- | --- | --- |
| 1 | conv1 | 576 | 32 | 5.6% | 1 024 |
| 2 | S1.a | 1 152 | 32 | 2.8% | 1 024 |
| 3 | S1.b | 1 152 | 32 | 2.8% | 1 024 |
| 4 | S2.sc | 128 | 64 | **50%** | 1 024 |
| 5 | S2.a | 1 152 | 64 | 5.6% | 1 024 |
| 6 | S2.b | 2 304 | 16 | 0.7% | 256 |
| 7 | S3.sc | 256 | 32 | **12.5%** | 256 |
| 8 | S3.a | 2 304 | 32 | 1.4% | 256 |
| 9 | S3.b | 4 608 | 8 | 0.2% | 64 |
| | **Total** | | | **2.9%** | **5 952** |

The two 1×1 stride-2 shortcuts are the clearest weakness: little computation per row but both input rows must still be loaded. This is quantitative support for the improvement direction in OI-12.

#### 1.4.3 Sensitivity to tile size

| `CIN_TILE × COUT_TILE` | PEs | Ideal cycles (ResNet-8) | Overall utilization |
| --- | --- | --- | --- |
| 4×4 | 16 | 790 528 | 98.8% |
| **8×8** | 64 | 206 848 | 94.4% |
| 16×16 | 256 | 56 320 | 86.7% |

Channels 16/32/64 are divisible by 4, 8 and 16, so only conv1 differs. This workload does **not refute** the 8×8 choice; it shows 16×16 is about 3.7 times faster with 4 times the PEs, while 4×4 is about 3.8 times slower. Choosing among these points is an area/time problem that needs synthesis data this document does not have (OI-18).

#### 1.4.4 Memory

| Memory | Full configuration (`K_MAX = 5`, `MAX_DIM = 256`) | Reduced R8 configuration (`K_MAX = 3`, `MAX_DIM = 32`) |
| --- | --- | --- |
| `weight_mem` | 1 600 × 512 = 819 200 bit | 576 × 512 = 294 912 bit |
| `line_buffer` | 1 280 × 512 = 655 360 bit | 96 × 512 = 49 152 bit |
| `skip_mem` | 2 048 × 64 = 131 072 bit | 2 048 × 64 = 131 072 bit |
| `bias_mem` | 64 × 32 = 2 048 bit | 64 × 32 = 2 048 bit |
| `output_fifo` | 16 × 64 = 1 024 bit | 16 × 64 = 1 024 bit |
| **Total** | **1 608 704 bit** | **478 208 bit** |

The R8 configuration fits ResNet-8 exactly (576 weight words, 2 048 skip words) and is an **optional** configuration; the full configuration is the default and covers the whole supported scope of Section 1.1. R8 is valid only after the assumptions in `line_buffer` have been reviewed (OI-10).

#### 1.4.5 Design decisions

| ID | Decision | Rationale |
| --- | --- | --- |
| DR-01 | Keep the 8×8 tile | Section 1.4.3: not refuted by the workload; the tile size fixes the structure of `pe`, `pe_array` and `adder_tree`. |
| DR-02 | `MAX_CIN = MAX_COUT = 64` | Stack 3 needs 64 channels. Exceeding Cout can be handled outside the hardware (multiple runs); exceeding Cin cannot, since it would need accumulation across runs and CONVX has no such path. |
| DR-03 | `relu_bypass` flag, default 0 (ReLU on) | The 1×1 shortcut has no ReLU. Default 0 means ReLU is on after reset. |
| DR-04 | Skip via a pre-loaded `skip_mem`, read sequentially | The pipeline has no back-pressure (Section 5.1), so the host cannot supply skip in step with each cycle. Read order equals group order, so only a sequential pointer is needed, no address from the FSM. |
| DR-05 | Add skip in the ADD_BIAS stage of `post_processing` | No extra stage; `PIPE_DELAY_TREE` and `PIPE_DELAY_TOTAL` stay 5 and 9. Trade-off: a 3-input adder in one stage (OI-14). |
| DR-06 | Separate `skip_shift`, maximum 23 | Allows the skip scale to differ from the output scale; limit 23 so that `sum` fits 33 bits (Section 4.3). |
| DR-07 | Add state `S_LOAD_SKIP` (entered only when `skip_en = 1`), keep the load order weight → bias → skip | Keeps `load_done` a 1-cycle pulse for all three load streams; the consequence is that the load-order obligation of OI-06 extends to the skip stream (OI-17). |
| DR-08 | One `requant_shift` per layer, floor only | Power-of-2 scales (QC-02). Consequence: not bit-exact against a TFLite reference model; accepted, a dedicated golden model is used. |
| DR-09 | Pooling, FC and inter-layer repacking done by the host | Out of scope; stated in Section 7.4 and OI-15. |
---

## 2. Architecture

### 2.1 Block diagram

```text
 host bus ──▶ cfg_reg_block ──cfg_*──▶ (every module that needs configuration)
                  │ frame_start ──▶ control_fsm, weight_mem, bias_mem, skip_mem, line_buffer
                  │ soft_reset  ──▶ output_fifo
                  ▲ busy / done ◀── control_fsm

 wload_* ──▶ weight_mem ──rd_weight──┐
 bload_* ──▶ bias_mem                │            control_fsm
 skip_*  ──▶ skip_mem                │              │ tap_rd_en, oy, ox, ky, kx,
 in_*    ──▶ line_buffer ──rd_data──┤              │ cin_tile_cnt, cout_tile_cnt
                                     ▼              │
                                 pe_array ──▶ adder_tree ──▶ accumulator_bank
                                                                │ acc_out
        bias_mem.rd_bias ──────────────────────────────────────▶│
        skip_mem.rd_skip ──────────────────────────────────────▶│
        (bias_rd_en ∧ skip_en ──▶ skip_mem.rd_en)               ▼
                                                        post_processing ──▶ output_fifo ──▶ out_*
                                                                                │ ofifo_almost_full
                                                                                ▼
                                                                          control_fsm
```

### 2.2 Dataflow and compute loops

**Output-Stationary**: one accumulator (corresponding to one output position × one cout_tile) holds the result throughout the kernel and cin_tile loops. Weights and activations are read anew on every tap and are not retained.

**Pixel streaming**: `line_buffer` keeps only the `K_MAX` most recent rows (default 5), not the whole feature map.

The **logical** order of the taps:

```text
for oy in [0, out_h):
  for ox in [0, out_w):
    for cout_tile in [0, num_cout_tiles):
      acc[0..COUT_TILE-1] = 0
      for ky in [0, K):
        for kx in [0, K):
          for cin_tile in [0, num_cin_tiles):
            act[i]      = pixel(oy*stride + ky - pad_top, ox*stride + kx - pad_left).channel[cin_tile*8 + i]   (0 if outside the image)
            w[i][j]     = weight(cout_tile, ky, kx, cin_tile)[i][j]
            acc[j]     += Σ_i act[i] * w[i][j]
      skip[j]  = skip_en ? skip_word(group_index)[j] : 0           # group_index increments by 1 per group (Section 6.12)
      out[j]   = quantize( acc[j] + bias[cout_tile*8 + j] + (skip[j] << skip_shift) )     # Section 4.2
      push out[0..COUT_TILE-1] to the output
```

A **group** is the set of all taps of one `(oy, ox, cout_tile)` tuple: `K × K × num_cin_tiles` taps. A **tap** is one `(ky, kx, cin_tile)` tuple of a group.

`control_fsm` issues **1 tap per cycle** (unless stalled, Section 5.5) and increments the counters in the order `cin_tile → kx → ky → cout_tile → ox → oy`. Results exit the pipeline **in issue order** (in-order), after a fixed latency (Section 5.2), so the flags `first_in_acc`, `last_in_acc`, `bias_rd_en` only need fixed-delay shift registers, with no tag or ID. This in-order property is what allows `skip_mem` to use a single sequential read pointer (DR-04).

### 2.3 Address formula

```text
weight_addr = ((cout_tile * K + ky) * K + kx) * num_cin_tiles + cin_tile
```

Used for both loading and reading. Loading at increasing addresses from 0 is exactly the traversal order `cout_tile → ky → kx → cin_tile`. The largest address (full configuration, `K = 5`, 8 tiles in each dimension) is 1 599, equal to `DEPTH − 1`.

### 2.4 Data layout

| Data | Width | Layout | Notes |
| --- | --- | --- | --- |
| Input pixel (`line_buffer.data_in`) | **512 bit** | Channel `c` at bits `[8c +: 8]`, `c = 0..63` | `cin_tile t` consists of channels `8t .. 8t+7`; `rd_data[i]` is channel `8t+i`. Channels `≥ in_channels` **shall** be 0. |
| Weight word (`weight_mem.data_in`) | 512 bit | `weight[i][j]` at bits `[(8i + j)*8 +: 8]`, `i` is the cin lane, `j` is the cout lane | 1 word = 1 tap `(cout_tile, ky, kx, cin_tile)`. Words per layer = `num_cout_tiles × K × K × num_cin_tiles`. Lanes `i ≥` actual cin and lanes `j ≥` actual cout **shall** be 0. |
| Bias (`bias_mem.data_in`) | 32 bit | 1 INT32 value per transfer, channel order `0, 1, 2, ...` | **Should** load a full `num_cout_tiles × 8` values (spare lanes equal 0). |
| Skip word (`skip_mem.data_in`) | 64 bit | Lane `j` at bits `[8j +: 8]`, signed INT8, corresponding to output channel `cout_tile*8 + j` | Same layout and same order as the output word (below). Word count = `out_h × out_w × num_cout_tiles`. |
| Output word (`output_fifo.data_out`) | 64 bit | Lane `j` at bits `[8j +: 8]`, corresponding to output channel `cout_tile*8 + j` | The word carries **no** tag. The receiver counts by itself: word count = `out_h × out_w × num_cout_tiles`; number of valid lanes in the last word of each pixel = `out_channels − (num_cout_tiles−1)×8`. |

Consequence: the `num_cout_tiles` consecutive output words of the same pixel, concatenated with tile 0's word at the lowest bits, form a valid input pixel for the next layer (channel `8t + j` at bit `64t + 8j`). This layout reduces inter-layer data movement to word concatenation (Section 7.4).

---

## 3. Parameterization

### 3.1 Compile-time parameters

| Name | Default | Meaning | Constraint |
| --- | --- | --- | --- |
| `CIN_TILE` | 8 | Number of parallel input channels (PE rows) | **Fixed at 8** (`adder_tree` is hand-written, OI-09) |
| `COUT_TILE` | 8 | Number of parallel output channels (PE columns) | |
| `K_MAX` | 5 | Largest kernel, also the number of `line_buffer` rows | The reduced configuration `K_MAX = 3` is only a sizing probe (Section 1.4.4) and requires re-checking OI-10. |
| `ACT_WIDTH` | 8 | Activation / weight bits | |
| `RESULT_WIDTH` | 16 | PE result bits | |
| `ADDER_WIDTH` | 20 | Adder-tree result bits | |
| `ACC_WIDTH` | 32 | Accumulator / bias bits | |
| `QUANT_OUT` | 8 | Output bits | |
| `MAX_CIN`, `MAX_COUT` | **64**, **64** | Largest Cin, Cout | |
| `MAX_DIM` | 256 | Largest H, W | **Shall** be a power of 2 (OI-10) |
| `OFIFO_DEPTH` | 16 | Depth of `output_fifo` | **Fixed at 16** (OI-08) |
| `SKIP_DEPTH` | 2048 | Number of `skip_mem` words | Bound on `out_h × out_w × num_cout_tiles` when `skip_en = 1` (REQ-SYS-13, OI-17) |
| `PIPE_DELAY_TREE` | 5 | Latency from tap issue to `tree_valid_in` | Shall match Section 5.3. |
| `PIPE_DELAY_TOTAL` | 9 | Latency from last tap to `quant_valid_out` | Shall match Section 5.3. |

### 3.2 Derived values (localparam in RTL)

| Name | Formula | Default value |
| --- | --- | --- |
| `DIM_W` | `$clog2(MAX_DIM) + 2` | 10 |
| `PIXEL_W` | `MAX_CIN × ACT_WIDTH` | **512** |
| `weight_mem.WORD_W` | `CIN_TILE × COUT_TILE × ACT_WIDTH` | 512 |
| `weight_mem.DEPTH` | `(MAX_COUT/COUT_TILE) × K_MAX² × (MAX_CIN/CIN_TILE)` | **1600** |
| `weight_mem.ADDR_W` | `$clog2(DEPTH)` | **11** |
| `bias_mem.DEPTH`, `ADDR_W` | `MAX_COUT`, `$clog2(DEPTH)` | **64, 6** |
| `skip_mem.WORD_W` | `COUT_TILE × ACT_WIDTH` | 64 |
| `skip_mem.DEPTH`, `ADDR_W` | `SKIP_DEPTH`, `$clog2(DEPTH)` | 2048, 11 |
| `line_buffer.ROW_DEPTH`, `ROW_ADDR_W` | `K_MAX × MAX_DIM`, `$clog2(ROW_DEPTH)` | 1280, 11 |
| `control_fsm.BADDR_W` | `$clog2(MAX_COUT)` | **6** |
| Width of `cfg_num_cin_tiles`, `cfg_num_cout_tiles` | `$clog2(MAX/TILE + 1)` | **4 bit** (maximum value 8 does not fit in 3 bits) |
| Width of `cin_tile_cnt`, `cout_tile_cnt` | `$clog2(MAX/TILE)` | **3 bit** (maximum value 7) |

### 3.3 Memory capacity

Full (default) configuration. The reduced R8 configuration is in Section 1.4.4.

| Memory | Size | Bits |
| --- | --- | --- |
| `weight_mem` | 1 600 × 512 | 819 200 |
| `bias_mem` | 64 × 32 | 2 048 |
| `skip_mem` | 2 048 × 64 | 131 072 |
| `line_buffer` | 1 280 × 512 | 655 360 |
| `output_fifo` | 16 × 64 | 1 024 |
| **Total** | | **1 608 704** |

### 3.4 Runtime configuration

Through the register interface (Section 6.1): `kernel_size`, `stride`, `pad_mode`, `in_channels`, `out_channels`, `in_height`, `in_width`, `requant_shift`, and `relu_bypass`, `skip_en`, `skip_shift`.

---

## 4. Data formats and arithmetic

### 4.1 Data types

| Signal | Width | Range | Notes |
| --- | --- | --- | --- |
| Activation, weight | 8 | [−128, 127] | |
| PE product (`pe.data_out`) | 16 | [−16256, +16384] | Largest is (−128)×(−128) |
| Adder-tree sum (`tree_out`) | 20 | abs(x) ≤ 131 072 | Needs 19 bits, RTL uses 20 |
| Accumulator (`acc_out`) | 32 | abs(x) ≤ 26 214 400 | See Section 4.3 |
| Bias | 32 | [−2³¹, 2³¹−1] | Full range |
| `skip_in` | 8 | [−128, 127] | From `skip_mem` |
| `skip_term` | 31 (internal) | abs(x) ≤ 2³⁰ | `skip_in << skip_shift`, `skip_shift ≤ 23` |
| `sum = acc + bias + skip_term` | 33 | abs(x) < 2³² | Internal to `post_processing` |
| `quant_out` | 8 | **[0, 127]** when ReLU is on; **[−128, 127]** when `relu_bypass = 1` | See Section 4.4 |

### 4.2 Requantize formula

```text
skip_term = skip_en ? (sign_extend(skip_in) <<< skip_shift) : 0     # skip_shift <= 23
sum       = acc_in + bias_in + skip_term                            # 33-bit signed, no overflow
act       = (relu_bypass || sum >= 0) ? sum : 0                     # ReLU: negative becomes 0, unless bypassed
shifted   = act >>> requant_shift                                   # arithmetic right shift = floor(act / 2^requant_shift)
quant_out = (shifted > 127) ? 127 : (shifted < -128) ? -128 : shifted[7:0]
```

Implementation notes:

- `shifted[7:0]` is a bit-select on a **named variable**; SystemVerilog does not allow a bit-select on an expression such as `(act >>> s)[7:0]`.
- `>>>` shall be applied to a **signed variable**. The `>>` operator in SystemVerilog is a logical shift even for signed operands; the result matches only when `act ≥ 0` (ReLU on). When `relu_bypass = 1`, using `>>` makes every negative value wrong.
- The thresholds 127 and −128 are derived from `(1 << (QUANT_OUT−1)) − 1` and `−(1 << (QUANT_OUT−1))`, not hard-coded.
- When `relu_bypass = 0`, `act ≥ 0` so `shifted ≥ 0` and the lower threshold is never reached.

### 4.3 Bit-width budget

| Quantity | Largest bound | Bits needed | RTL bits | Conclusion |
| --- | --- | --- | --- | --- |
| Sum of 8 products | 8 × 16 384 = 131 072 | 19 | 20 | Sufficient |
| Taps per group | 25 × 8 = 200 tree sums | | | |
| Accumulator | 200 × 131 072 = 26 214 400 (< 2²⁵) | 26 | 32 | Sufficient, 6 bits spare |
| `skip_term` | 128 × 2²³ = 2³⁰ (`skip_shift ≤ 23`) | 31 | 33 (inside `sum`) | Sufficient |
| `sum` | abs(acc) ≤ 26 214 400, abs(bias) ≤ 2³¹, abs(skip_term) ≤ 2³⁰ ⇒ abs(sum) ≤ 3 247 439 872 < 2³² | 33 | 33 | Just enough, no overflow |

The limit `skip_shift ≤ 23` is the condition that makes the last row correct: with `skip_shift = 24`, `skip_term` can reach 2³¹ and the sum of the three terms can exceed 2³².

### 4.4 Rounding and consequences

- **Floor only.** `shifted` is an arithmetic right shift, with no `2^(shift−1)` added beforehand. For negative numbers, floor rounds toward −∞ (for example `−1 >>> 1 = −1`). The difference from round-to-nearest is at most 1 unit before saturation. The reference model **shall** use the same rule (for example right shift on signed integers in Python or NumPy).
- When `relu_bypass = 0`: ReLU comes **before** requantize so `quant_out ∈ [0, 127]`; the value −128 does not appear.
- When `relu_bypass = 1`: `quant_out ∈ [−128, 127]`, with saturation on both sides.
- With `requant_shift = 31`, `shifted ≤ 1` (when ReLU is on). Upper saturation (`shifted > 127`) occurs only when `requant_shift ≤ 24`.

### 4.5 Software-side quantization constraints (QC)

These constraints are not requirements on the RTL but on the model fed into CONVX. Violating them still gives results that are bit-exact with the golden model but numerically meaningless.

| ID | Constraint | Reason |
| --- | --- | --- |
| QC-01 | Zero-point of activations and weights equals 0 (symmetric quantization). | Zero-padding inserts the value 0; there is no hardware to correct for zero-point. |
| QC-02 | The scale of every tensor is a power of 2; for each layer `s_out = s_x · s_w · 2^requant_shift`. | There is only one shift per layer, no scale multiplication. |
| QC-03 | Batch Norm **shall** be folded into weight and bias before quantization; bias is INT32 at scale `s_x · s_w`. | The hardware has only MAC + bias. |
| QC-04 | For a layer with skip: `skip_shift = log2(s_skip / (s_x · s_w))` **shall** be an integer in [0, 23]. When `s_skip = s_out`, `skip_shift = requant_shift`. | `skip_term` is aligned to the same scale as the accumulator (Section 4.2). |
| QC-05 | Activations after ReLU lie in [0, 127] (7 effective bits); the training or quantization model **shall** clip accordingly. Tensors of a `relu_bypass = 1` layer are signed, [−128, 127]. | Section 4.4. |
| QC-06 | `SAME` padding follows the TensorFlow/Keras convention: `pad_top = floor(pad_total / 2)`. For 3×3 stride 2 on an even-sized image, `pad_total = 1` so padding is only at the bottom and right. A model trained in PyTorch with symmetric `padding = 1` samples at different positions; asymmetric padding must be used to match. | Matches the formula in Section 6.1. |
| QC-07 | Quantization-aware training (QAT) or post-training quantization (PTQ) **shall** simulate the exact floor and saturation rules of Section 4.2. | Avoids a mismatch between model and hardware. |

---

## 5. Timing and pipeline

### 5.1 Principles

The datapath `weight_mem / line_buffer → pe_array → adder_tree → accumulator_bank → post_processing` is a **linear pipeline, with no branching and no back-pressure**. Every transaction passes through with fixed latency and **without reordering**. Only `control_fsm` has the authority to stop issuing new taps (stall, Section 5.5). The auxiliary reads of `bias_mem` and `skip_mem` follow the same delayed flags and are therefore part of this pipeline.

### 5.2 Latency budget

Let **T** be the cycle in which `control_fsm.tap_rd_en = 1` for a tap. For the **last** tap of a group, the milestones are:

| Cycle | Visible signals | Stage latency |
| --- | --- | --- |
| T | `tap_rd_en`, `oy`, `ox`, `ky`, `kx`, `cin_tile_cnt`, `cout_tile_cnt` | |
| T+1 | `line_buffer.buf_rd_valid` / `rd_data`; `weight_mem.rd_valid` / `rd_weight` (= `pe_array.valid_in`) | 1 (memory read) |
| T+2 | `pe_array.valid_out` / `product_out` (= `adder_tree.pe_valid_in`) | 1 (`pe_array`) |
| T+3 | `adder_tree` stage 1 | 3 (`adder_tree`) |
| T+4 | `adder_tree` stage 2 | |
| T+5 | `adder_tree.tree_out_valid` / `tree_out` (= `accumulator_bank.tree_valid_in`); `control_fsm.first_in_acc`, `last_in_acc`, `bias_rd_en`, `bias_rd_base`; `skip_mem.rd_en` (= `bias_rd_en ∧ skip_en`) | |
| T+6 | `accumulator_bank.acc_out_valid` / `acc_out`; `bias_mem.rd_valid` / `rd_bias`; `skip_mem.rd_valid` / `rd_skip` (= `post_processing.acc_valid_in` / `bias_in` / `skip_in`) | 1 (`accumulator_bank`) |
| T+7 | `post_processing` stage 1 (`bias_in_done`) | 3 (`post_processing`) |
| T+8 | `post_processing` stage 2 (`relu_done`) | |
| T+9 | `post_processing.quant_valid_out` / `quant_out` (= `output_fifo.valid_in`) | |
| T+10 | `output_fifo.valid_out` / `data_out` (if the FIFO is empty) | 1 (FIFO write) |

### 5.3 Derived constants

```text
PIPE_DELAY_TREE  = 1 (memory read) + 1 (pe_array) + 3 (adder_tree)            = 5
PIPE_DELAY_TOTAL = PIPE_DELAY_TREE + 1 (accumulator_bank) + 3 (post_proc.)    = 9
```

- `PIPE_DELAY_TREE` is the depth of the two shift registers `first_pipe` / `last_pipe` (together with `delay_cout_cnt_bias`) in `control_fsm`.
- `PIPE_DELAY_TOTAL` is the threshold of `drain_cnt` in `S_DRAIN` and the basis of `ofifo_almost_full`.
- Adding or removing a pipeline stage at any point **shall** be accompanied by an update of these two constants.
- Neither constant is affected by the skip addition (DR-05): it lives in the existing ADD_BIAS stage. If the 3-input adder fails timing and must be split into an additional stage (OI-14), `PIPE_DELAY_TOTAL` becomes 10 and the related REQs must change accordingly.

### 5.4 Synchronizing control flags with data

`first_in_acc`, `last_in_acc` and `bias_rd_en` are produced by `control_fsm` using a shift register of depth `PIPE_DELAY_TREE` so that they **coincide exactly in cycle** with `tree_in` of the corresponding tap. `bias_rd_en` reuses `last_in_acc` itself: because `bias_mem` takes 1 cycle to read, `rd_bias` / `rd_valid` automatically coincide in cycle with `accumulator_bank.acc_out_valid` (T+6). `skip_mem` uses the same mechanism: `rd_en = bias_rd_en ∧ skip_en`, so `rd_skip` also coincides at cycle T+6.

### 5.5 Stall

`control_fsm` stops issuing taps when `s_run_stall = 1`:

| Condition | When evaluated | Reason |
| --- | --- | --- |
| `ofifo_almost_full = 1` | **Only at a group boundary** (`cin_tile = 0 ∧ kx = 0 ∧ ky = 0`) | Never stop in the middle of a group |
| `window_ready = 0` | **Every cycle** in `S_RUN` | The row data to be read has not been fully loaded yet |
| `oy` differs from its value in the previous cycle | **Every cycle** in `S_RUN` | `window_ready` follows a change of `oy` one cycle late (Section 6.4); a tap issued in that cycle could read a row that is not loaded yet (REQ-FSM-10) |

`s_run_stall` is defined in Section 6.11.

During a stall, the shift registers continue to shift **unconditionally** every cycle; only the first stage (index 0) is gated by `tap_rd_en` so that no spurious pulse is injected. Consequence: the tap stream entering the pipeline may contain "bubbles" (valid = 0) without corrupting accumulation, because `accumulator_bank` holds `acc_reg` when `tree_valid_in = 0` (REQ-ACC-04).

### 5.6 Throughput

- **Ideal**: 1 tap per cycle. Minimum cycles in `S_RUN` = `out_h × out_w × num_cout_tiles × K² × num_cin_tiles`. For ResNet-8 this is 206 848 cycles (Section 1.4.2).
- **Settling cycles**: one cycle without a tap each time `oy` changes (REQ-FSM-10), that is `out_h − 1` cycles per layer. For ResNet-8 this totals 159 cycles (0.08%).
- **Row loading**: a new pixel is accepted only when `window_ready = 0` (REQ-LBUF-03), so row loading and computing do not overlap. Each time `oy` increments, `stride` more rows must be loaded, about `stride × in_width` cycles (if the host supplies 1 pixel per cycle), before the remaining taps of the new output row can be issued (OI-12). For ResNet-8 this adds about 5 952 cycles (2.9% of the total), very unevenly distributed: the two 1×1 stride-2 shortcuts bear 50% (S2.sc) and 12.5% (S3.sc), see Table 1.4.2b. This is an analytical estimate.
- **Output stalls**: when `output_fifo` is nearly full and the receiver has not drained it.

---

## 6. Module specifications

Each module follows the same template: function, ports, behavior, requirements, constraints. Widths are given at default values (Section 3). 

### 6.1 `cfg_reg_block` — Configuration register block

**Function.** An APB-lite interface (no wait states) for configuring the layer, starting it, and monitoring status. Computes derived values (output size, padding, tile counts) combinationally. Provides the `POST_CFG` register for `relu_bypass`, `skip_en`, `skip_shift`.

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `addr` | in | 8 | Register address |
| `wdata`, `wen` | in | 32, 1 | Write |
| `rdata`, `ren` | out, in | 32, 1 | Read, `rdata` is combinational |
| `busy_in`, `done_in` | in | 1 | From `control_fsm` |
| `frame_start` | out | 1 | Layer start pulse, combinational from the bus |
| `soft_reset` | out | 1 | Pulse that clears `output_fifo`, combinational from the bus |
| `cfg_error` | out | 1 | Invalid configuration |
| `cfg_kernel_size` | out | 3 | |
| `cfg_stride` | out | 2 | |
| `cfg_pad_mode` | out | 1 | 0 = VALID, 1 = SAME |
| `cfg_in_channels`, `cfg_out_channels` | out | 8, 8 | Valid values up to 64 |
| `cfg_in_height`, `cfg_in_width` | out | `DIM_W` | |
| `cfg_requant_shift` | out | 5 | |
| `cfg_relu_bypass` | out | 1 | 1 = bypass ReLU |
| `cfg_skip_en` | out | 1 | 1 = the layer adds skip |
| `cfg_skip_shift` | out | 5 | Left shift of skip, valid 0..23 |
| `cfg_num_cin_tiles`, `cfg_num_cout_tiles` | out | **4**, **4** | Derived, maximum 8 |
| `cfg_out_h`, `cfg_out_w` | out | `DIM_W` | Derived |
| `cfg_pad_top`, `cfg_pad_left` | out | 3, 3 | Derived |

**Register map.**

| Address | Name | Fields | Access | Notes |
| --- | --- | --- | --- | --- |
| 0x00 | `CTRL` | [0] START, [1] SOFT_RESET | W | Write 1 to generate a pulse, there is no storage register. Reads back 0. |
| 0x04 | `STATUS` | [0] BUSY, [1] DONE, [2] ERROR | R | Writes are ignored |
| 0x08 | `LAYER_CFG0` | [2:0] kernel_size, [4:3] stride, [5] pad_mode | RW | |
| 0x0C | `LAYER_CFG1` | [7:0] in_channels, [15:8] out_channels | RW | |
| 0x10 | `LAYER_CFG2` | [9:0] in_height, [19:10] in_width | RW | |
| 0x14 | `REQUANT_CFG` | [4:0] requant_shift | RW | |
| 0x18 | `POST_CFG` | [0] relu_bypass, [1] skip_en, [6:2] skip_shift | RW | |

Unused bits read as 0. Addresses outside the table read as 0 and writes to them have no effect. The reset value of every configuration field is 0 (so after reset `relu_bypass = 0` means ReLU on, `skip_en = 0` means no skip addition).

**Error conditions (`cfg_error`).** Combinational and continuous on the current register values, equal to 1 when at least one condition holds:

- `kernel_size ∉ {1, 3, 5}`
- `stride ∉ {1, 2}`
- `in_channels = 0` or `> MAX_CIN`; `out_channels = 0` or `> MAX_COUT` (`MAX_CIN = MAX_COUT = 64` by default)
- `in_height = 0` or `> MAX_DIM`; `in_width = 0` or `> MAX_DIM`
- `skip_en = 1` and `skip_shift > 23`
- `pad_mode = VALID` and (`in_height < kernel_size` or `in_width < kernel_size`)
- `skip_en = 1` and `out_h × out_w × num_cout_tiles > SKIP_DEPTH` (`SKIP_DEPTH` is a compile-time parameter of `cfg_reg_block`, Section 3.1)

The last two conditions use the derived values defined below. When an earlier condition already holds, `cfg_error` is 1 regardless of the derived values.

After reset all fields equal 0 so `ERROR = 1` until the configuration is complete.

**Derived values** (combinational and continuous; `control_fsm` only reads them and does not recompute): formulas:

```text
num_cin_tiles  = ceil(in_channels  / CIN_TILE)        # 1..8
num_cout_tiles = ceil(out_channels / COUT_TILE)       # 1..8

VALID:  out_h = floor((in_height - K) / stride) + 1        out_w similarly        pad_top = pad_left = 0
SAME :  out_h = ceil(in_height / stride)                   out_w = ceil(in_width / stride)
        pad_total_h = max((out_h - 1) * stride + K - in_height, 0)
        pad_total_w = max((out_w - 1) * stride + K - in_width,  0)
        pad_top  = floor(pad_total_h / 2)                  pad_left = floor(pad_total_w / 2)
```

Bottom and right padding have no registers of their own; they are derived from the image size inside `line_buffer` (the `is_pad` flag).

**Requirements.**

| ID | Requirement |
| --- | --- |
| REQ-CFG-01 | After reset, every configuration field **shall** equal 0 (hence `cfg_error = 1`). This includes the fields of `POST_CFG`. |
| REQ-CFG-02 | A write to `LAYER_CFG0/1/2`, `REQUANT_CFG` or `POST_CFG` **shall** update the corresponding field at the rising edge ending the write cycle (visible from the next cycle). A write to any other address **shall not** change any state. |
| REQ-CFG-03 | `frame_start` **shall** be 1 exactly in the cycle where `wen ∧ addr = CTRL ∧ wdata[0] ∧ ¬cfg_error`, and 0 in every other cycle. When `cfg_error = 1`, START is ignored, with no response other than `STATUS.ERROR`. |
| REQ-CFG-04 | `soft_reset` **shall** be 1 exactly in the cycle where `wen ∧ addr = CTRL ∧ wdata[1] ∧ ¬busy_in`. When `busy_in = 1` it **shall not** generate a pulse. |
| REQ-CFG-05 | `STATUS = {29'd0, ERROR, DONE, BUSY}`. `DONE` is cleared by `frame_start` (higher priority), set by `done_in`, and held until the next START. |
| REQ-CFG-06 | `cfg_error` **shall** follow exactly the error-condition list above, including the conditions on `skip_shift`, on the image size versus the kernel (`VALID`) and on the skip capacity. |
| REQ-CFG-07 | Derived values **shall** follow the formulas above, be combinational, and `cfg_num_cin_tiles`, `cfg_num_cout_tiles` **shall** be able to represent the value 8 (4 bits). They are meaningful only when `cfg_error = 0`. |
| REQ-CFG-08 | `rdata` **shall** equal 0 when `ren = 0`. |
| REQ-CFG-09 | `cfg_relu_bypass`, `cfg_skip_en`, `cfg_skip_shift` **shall** equal the fields `POST_CFG[0]`, `POST_CFG[1]`, `POST_CFG[6:2]`; reading `POST_CFG` **shall** return exactly those fields, with unused bits equal to 0. |

### 6.2 `weight_mem` — Weight memory and loader

**Function.** Stores all weights of the layer (**1 600** words × 512 bits), loaded as a stream, read 1 word per tap.

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `frame_start` | in | 1 | From `cfg_reg_block` |
| `cfg_kernel_size`, `cfg_num_cin_tiles` | in | 3, **4** | Latched at `frame_start` |
| `valid_in`, `ready_in` | in, out | 1 | `ready_in` is always 1 |
| `data_in` | in | 512 | Weight word (Section 2.4) |
| `last_in` | in | 1 | Marks the last word |
| `load_done` | out | 1 | Pulse reporting load complete |
| `rd_en` | in | 1 | From `control_fsm.tap_rd_en` |
| `cout_tile_cnt`, `cin_tile_cnt` | in | **3**, **3** | |
| `ky`, `kx` | in | 3, 3 | |
| `rd_valid` | out | 1 | = `rd_en` delayed by 1 cycle |
| `rd_weight` | out | 8 × 8 × INT8 | `[CIN_TILE-1:0][COUT_TILE-1:0]` |

**Behavior.**

- **Load.** Every cycle with `valid_in = 1`, write `data_in` into `mem[wr_ptr]` and increment `wr_ptr` by 1; after the word with `last_in`, `wr_ptr` returns to 0. `frame_start` returns `wr_ptr` to 0 and latches `cfg_kernel_size`, `cfg_num_cin_tiles`.
- **Read.** The address `weight_addr` follows Section 2.3 using the **latched** values; `ADDR_W = 11`. The data read is captured in a flop, so it has 1 cycle of latency; `rd_weight` is meaningful only when `rd_valid = 1`.

**Requirements.**

| ID | Requirement |
| --- | --- |
| REQ-WMEM-01 | `ready_in` **shall** always be 1. Each cycle with `valid_in = 1` **shall** write `data_in` to the correct address `wr_ptr` and then increment `wr_ptr`; after the word with `last_in`, `wr_ptr` **shall** return to 0. |
| REQ-WMEM-02 | `frame_start` **shall** return `wr_ptr` to 0 and latch `cfg_kernel_size`, `cfg_num_cin_tiles`; the read address **shall** use the latched values. |
| REQ-WMEM-03 | `load_done = valid_in ∧ ready_in ∧ last_in` (combinational, a pulse in exactly the cycle the last word is received). |
| REQ-WMEM-04 | `rd_en = 1` in cycle T **shall** give `rd_valid = 1` and `rd_weight = mem[weight_addr]` in cycle T+1; `rd_en = 0` in cycle T **shall** give `rd_valid = 0` in T+1. |
| REQ-WMEM-05 | `rd_weight[i][j]` **shall** equal bits `[(8i + j)*8 +: 8]` of the word read. |

**Constraints.** Reading an address not loaded in the current load is undefined. `frame_start` does not clear memory contents. Loading shall not occur during `S_RUN`. The largest address `1 599 = DEPTH − 1` is reached only when `K = 5`, 8 cout tiles, 8 cin tiles (Section 2.3).

### 6.3 `bias_mem` — Bias memory

**Function.** Stores **64** INT32 biases, loaded one value at a time, reads 8 adjacent values for one cout_tile.

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n`, `frame_start` | in | 1 | |
| `valid_in`, `ready_in` | in, out | 1 | `ready_in` is always 1 |
| `data_in` | in | 32 | 1 bias per transfer |
| `last_in` | in | 1 | |
| `load_done` | out | 1 | Pulse reporting load complete |
| `rd_en` | in | 1 | From `control_fsm.bias_rd_en` |
| `rd_base` | in | **6** | From `control_fsm.bias_rd_base`, in practice ∈ {0, 8, …, 56} |
| `rd_valid` | out | 1 | = `rd_en` delayed by 1 cycle |
| `rd_bias` | out | 8 × INT32 | `[COUT_TILE-1:0]` |

**Behavior.** Loading is the same as `weight_mem` (write pointer increments, returns to 0 after `last_in`, returns to 0 at `frame_start`). Read: `rd_bias[i] = bias_reg[rd_base + i]` for `i = 0..7`, a combinational mux followed by 1 flop stage; `rd_bias` is meaningful only when `rd_valid = 1`. The addition `rd_base + i` has `i` as an elaboration-time constant, so it is not a multiplication.

**Requirements.**

| ID | Requirement |
| --- | --- |
| REQ-BMEM-01 | `ready_in` **shall** always be 1; each cycle with `valid_in = 1` **shall** write `data_in` into `bias_reg[wr_ptr]` and then increment `wr_ptr`; after `last_in` it **shall** return to 0. |
| REQ-BMEM-02 | `frame_start` **shall** return `wr_ptr` to 0. |
| REQ-BMEM-03 | `load_done = valid_in ∧ ready_in ∧ last_in` (combinational). |
| REQ-BMEM-04 | `rd_en = 1` in cycle T **shall** give `rd_valid = 1` and `rd_bias[i] = bias_reg[rd_base + i]` in cycle T+1. |

### 6.4 `line_buffer`

**Function.** Receives pixels in raster order, holds the 5 most recent rows, returns the `CIN_TILE` activations of one tap, and generates zero-padding by itself.

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n`, `frame_start` | in | 1 | |
| `cfg_kernel_size` | in | 3 | Latched at `frame_start` |
| `cfg_in_height`, `cfg_in_width` | in | `DIM_W` | Latched at `frame_start` |
| `cfg_stride` | in | 2 | Latched at `frame_start` |
| `cfg_pad_top`, `cfg_pad_left` | in | 3, 3 | Latched at `frame_start` |
| `valid_in`, `ready_in` | in, out | 1 | `ready_in = !window_ready` |
| `data_in` | in | **512** | 1 pixel, all channels |
| `window_ready` | out | 1 | Enough data for the current `oy` |
| `rd_en` | in | 1 | From `control_fsm.tap_rd_en` |
| `oy`, `ox` | in | `DIM_W` | |
| `ky`, `kx` | in | 3, 3 | |
| `cin_tile_cnt` | in | **3** | |
| `buf_rd_valid` | out | 1 | = `rd_en` delayed by 1 cycle |
| `rd_data` | out | 8 × INT8 | `[CIN_TILE-1:0]` |

**Storage.** A 1-D array `row_buf[0 : K_MAX*MAX_DIM-1]`, each element **512 bits**. Address `row_addr(r, c) = r × MAX_DIM + c` (implemented with a shift, so `MAX_DIM` must be a power of 2). A pixel in image row `r` is stored in **slot `r mod 5`**, regardless of whether `K` is 1, 3 or 5.

**Write counters.** `wr_x`, `wr_y` (`wr_y` runs 0..4 circularly), `written_row`. After `frame_start`: `wr_x = wr_y = 0`, `written_row = pad_top`. For each pixel received: write to `row_buf[row_addr(wr_y, wr_x)]`; at the end of a row, `wr_x = 0`, `wr_y` increments circularly, `written_row` increments by 1.

**Window ready.**

```text
oy_scaled      = oy * stride
max_row_needed = (oy_scaled + K - 1 - pad_top > in_height - 1) ? in_height + pad_top
                                                              : oy_scaled + K      # register, updated every cycle from oy
window_ready   = (written_row >= max_row_needed)
ready_in       = !window_ready
```

`written_row` also counts `pad_top`, so it can be compared directly with `oy_scaled + K`. Because `max_row_needed` is a **register** (it cuts the critical path from `oy`), `window_ready` reflects a change of `oy` one cycle later; `control_fsm` therefore issues no tap in the cycle immediately after `oy` changes (REQ-FSM-10).

**Reading one tap.**

```text
row_idx  = oy * stride + ky - pad_top
col_idx  = ox * stride + kx - pad_left
is_pad   = (row_idx < 0) or (row_idx >= in_height) or (col_idx < 0) or (col_idx >= in_width)
rd_data[i] <= is_pad ? 0 : row_buf[row_addr(row_idx mod 5, col_idx)] channel (cin_tile_cnt*8 + i)
```

**Requirements.**

| ID | Requirement |
| --- | --- |
| REQ-LBUF-01 | Pixels **shall** be accepted in raster order, one handshake `valid_in ∧ ready_in` per pixel; a frame consists of `in_height × in_width` pixels. |
| REQ-LBUF-02 | A pixel in image row `r` **shall** be located in slot `r mod 5`. |
| REQ-LBUF-03 | `ready_in` **shall** equal `!window_ready`. When `window_ready = 1`, a new pixel **shall not** be accepted. (At that point the row needed for the current `oy` is not overwritten because `K ≤ K_MAX`: the slot about to be written holds a row older than the first row still needed.) |
| REQ-LBUF-04 | `window_ready` **shall** be computed per the formula above; after `frame_start`, `written_row = pad_top`. |
| REQ-LBUF-05 | A tap with `is_pad = 1` **shall** return activation 0 on every lane. |
| REQ-LBUF-06 | `rd_en = 1` in cycle T **shall** give `buf_rd_valid = 1` and `rd_data` per the formula above in cycle T+1; `rd_data` is meaningful only when `buf_rd_valid = 1`. |
| REQ-LBUF-07 | A tap issued in cycle T with `window_ready = 1`, when `control_fsm` issues taps per REQ-FSM-05 and REQ-FSM-10, **shall** read only rows already fully written at T. |

**Constraints.** `frame_start` and `valid_in` **shall not** occur in the same cycle (the pixel would be discarded). Rows not yet written, and `rd_data` while `buf_rd_valid = 0`, carry no meaning.

### 6.5 `pe` — Processing Element

**Parameters.** `ACT_WIDTH` = 8, `RESULT_WIDTH` = 16 (Section 3.1).

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `valid_in` | in | 1 | Operands valid |
| `weight_in`, `act_in` | in | `ACT_WIDTH`, signed | Operands |
| `data_out` | out | `RESULT_WIDTH`, signed | Product, meaningful only when `valid_out = 1` |
| `valid_out` | out | 1 | `valid_in` delayed by 1 cycle |

**Behavior.** A 1-stage pipeline: when `valid_in = 1`, `result <= weight_in × act_in`; `valid_out <= valid_in`; `data_out = result`.

| ID | Requirement |
| --- | --- |
| REQ-PE-01 | `valid_in = 1` in cycle N **shall** give `data_out = weight_in × act_in` (16-bit signed, no overflow) and `valid_out = 1` in cycle N+1. |
| REQ-PE-02 | `valid_in = 0` in cycle N **shall** give `valid_out = 0` in N+1; `data_out` is **meaningful only when `valid_out = 1`**. |
| REQ-PE-03 | After reset, `valid_out = 0`. |

### 6.6 `pe_array` — 8×8 PE array

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `valid_in` | in | 1 | |
| `act_in[CIN_TILE-1:0]` | in | 8 × INT8 | Activation of input channel `i`, broadcast to row `i` |
| `weight_in[CIN_TILE-1:0][COUT_TILE-1:0]` | in | 64 × INT8 | |
| `product_out[CIN_TILE-1:0][COUT_TILE-1:0]` | out | 64 × INT16 | Meaningful only when `valid_out = 1` |
| `valid_out` | out | 1 | `valid_in` delayed by 1 cycle |

**Behavior.** 64 instances of `pe`. `act_in[i]` is broadcast to the whole row `i`. `valid_out` is taken from PE `[0][0]` as a representative because all PEs have the same latency.

| ID | Requirement |
| --- | --- |
| REQ-PEA-01 | `product_out[i][j] = act_in[i] × weight_in[i][j]` in cycle N+1 when `valid_in = 1` in cycle N. |
| REQ-PEA-02 | `valid_out` **shall** equal `valid_in` delayed by 1 cycle. |

`weight_in[i][j]` is used for exactly 1 MAC cycle and is not retained.

### 6.7 `adder_tree` — Adder tree

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `pe_valid_in` | in | 1 | |
| `pe_in[CIN_TILE-1:0][COUT_TILE-1:0]` | in | 64 × INT16 | Products from `pe_array` |
| `tree_out[COUT_TILE-1:0]` | out | 8 × INT20 | Column sums, meaningful only when `tree_out_valid = 1` |
| `tree_out_valid` | out | 1 | `pe_valid_in` delayed by 3 cycles |

**Behavior.** For each column `j`, add the 8 products in a 3-stage tree: stage 1 has 4 pairs (`0+1`, `2+3`, `4+5`, `6+7`, 17 bits), stage 2 has 2 pairs (18 bits), stage 3 has 1 pair (20-bit result).

| ID | Requirement |
| --- | --- |
| REQ-TREE-01 | `tree_out[j] = Σ_{i=0..7} pe_in[i][j]` in cycle N+3 when `pe_valid_in = 1` in cycle N. |
| REQ-TREE-02 | `tree_out_valid` **shall** equal `pe_valid_in` delayed by 3 cycles. |
| REQ-TREE-03 | `tree_out` is **meaningful only when** `tree_out_valid = 1`. |

**Constraint.** The tree is hand-written for `CIN_TILE = 8` (OI-09).

### 6.8 `accumulator_bank` — Accumulator

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `tree_valid_in` | in | 1 | |
| `tree_in` | in | 8 × INT20 | |
| `first_in`, `last_in` | in | 1 | First / last tap flags of a group, already delayed by `PIPE_DELAY_TREE` cycles, meaningful only when `tree_valid_in = 1` |
| `acc_out` | out | 8 × INT32 | |
| `acc_out_valid` | out | 1 | 1-cycle pulse |

**Behavior.** Has `COUT_TILE` 32-bit `acc_reg` registers.

- When `tree_valid_in`: `acc_reg[j] <= (first_in ? 0 : acc_reg[j]) + tree_in[j]`.
- When `tree_valid_in ∧ last_in`: `acc_out[j] <= first_in ? tree_in[j] : acc_reg[j] + tree_in[j]` and `acc_out_valid` goes to 1 in the next cycle. The branch `first_in ? tree_in[j]` handles a 1-tap group (K = 1, `num_cin_tiles = 1`).

The largest accumulator bound is 26 214 400, because a group may have up to `25 × 8 = 200` taps (Section 4.3); 32 bits are sufficient.

| ID | Requirement |
| --- | --- |
| REQ-ACC-01 | When `tree_valid_in = 1`, `acc_reg[j]` **shall** receive `(first_in ? 0 : acc_reg[j]) + tree_in[j]` (sign-extended). |
| REQ-ACC-02 | `tree_valid_in ∧ last_in` in cycle N **shall** give `acc_out[j] = (first_in ? tree_in[j] : acc_reg[j] + tree_in[j])` and `acc_out_valid = 1` in cycle N+1. `acc_out_valid` **shall** be 0 in every other cycle. `acc_out` is meaningful only when `acc_out_valid = 1`. |
| REQ-ACC-03 | A 1-tap group (`first_in = last_in = 1` in the same cycle) **shall** give `acc_out = tree_in`, independent of the old `acc_reg`. |
| REQ-ACC-04 | When `tree_valid_in = 0`, `acc_reg` **shall** hold its value. |

### 6.9 `post_processing` — Bias, Skip, ReLU, Requantize

**Function.** A 3-stage pipeline, `COUT_TILE` lanes in parallel: add bias and (optionally) skip, ReLU (optional), arithmetic right shift, then saturate to INT8.

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `acc_valid_in` | in | 1 | From `accumulator_bank.acc_out_valid`, a 1-cycle pulse per group |
| `acc_in` | in | 8 × INT32 | From `accumulator_bank.acc_out` |
| `bias_in` | in | 8 × INT32 | From `bias_mem.rd_bias`, must be ready in exactly the `acc_valid_in` cycle |
| `skip_in` | in | 8 × INT8 | From `skip_mem.rd_skip`, must be ready in exactly the `acc_valid_in` cycle when `skip_en = 1` |
| `skip_en` | in | 1 | From `cfg_skip_en` |
| `skip_shift` | in | 5 | From `cfg_skip_shift`, valid 0..23 |
| `relu_bypass` | in | 1 | From `cfg_relu_bypass` |
| `requant_shift` | in | 5 | From `cfg_requant_shift`, 0..31 |
| `quant_out` | out | 8 × INT8 | **Signed** |
| `quant_valid_out` | out | 1 | |

**Behavior.**

| Stage | Internal valid flag | Operation (per lane `j`) |
| --- | --- | --- |
| 1. ADD_BIAS | `bias_in_done` | `skip_term[j] = skip_en ? (sext(skip_in[j]) <<< skip_shift) : 0`; `sum[j] = acc_in[j] + bias_in[j] + skip_term[j]` (33 bits), captured only when `acc_valid_in` |
| 2. RELU | `relu_done` | `relu_out[j] = (relu_bypass ∨ sum[j] ≥ 0) ? sum[j] : 0` |
| 3. REQUANT_SAT | `quant_valid_out` | `shifted = relu_out[j] >>> requant_shift` (**arithmetic** right shift, on a signed variable); `quant_out[j] = (shifted > 127) ? 127 : (shifted < −128) ? −128 : shifted[7:0]` |

The thresholds 127 and −128 are derived from `(1 << (QUANT_OUT−1)) − 1` and `−(1 << (QUANT_OUT−1))`, not hard-coded.

**Sampling points of configuration signals.** For a transaction entering in cycle N: `skip_en`, `skip_shift`, `skip_in` at stage 1 (cycle N); `relu_bypass` at stage 2 (cycle N+1); `requant_shift` at stage 3 (cycle N+2). All four **shall** be stable per REQ-SYS-07.

**Requirements.**

| ID | Requirement |
| --- | --- |
| REQ-POST-01 | Each lane **shall** compute `quant_out` correctly per Section 4.2 (floor, ReLU depending on `relu_bypass`, saturation at 127 and −128). |
| REQ-POST-02 | `acc_valid_in = 1` in cycle N **shall** give `quant_valid_out = 1` in cycle N+3. The module **shall** accept 1 transaction per cycle continuously, with no back-pressure. |
| REQ-POST-03 | `quant_valid_out = 1` **only if** `acc_valid_in = 1` 3 cycles earlier (no "ghost" valid). |
| REQ-POST-04 | `skip_en` / `skip_shift` are read at stage 1, `relu_bypass` at stage 2, `requant_shift` at stage 3. These values **shall** be stable per REQ-SYS-07. |
| REQ-POST-05 | `acc_in`, `bias_in`, `skip_in` are meaningful only when `acc_valid_in = 1`; data in cycles with valid = 0 **shall not** affect the result. |
| REQ-POST-06 | Asynchronous reset **shall** force `quant_valid_out` and every internal valid flag to 0 immediately; in-flight transactions are discarded. |
| REQ-POST-07 | When `quant_valid_out = 1`, no lane of `quant_out` **shall** contain X/Z. |
| REQ-POST-08 | When `skip_en = 1`, `sum[j]` **shall** additionally include `sext(skip_in[j]) <<< skip_shift`; with `skip_shift ≤ 23`, `sum` **shall not** overflow 33 bits (Section 4.3). |
| REQ-POST-09 | When `relu_bypass = 1`, stage 2 **shall** pass `sum` through unchanged; when `relu_bypass = 0`, a negative `sum` **shall** become 0. |
| REQ-POST-10 | When `skip_en = 0`, the value of `skip_in` (including X/Z) **shall not** affect `quant_out`. |
| REQ-POST-11 | The shift at stage 3 **shall** be an arithmetic right shift: with `relu_bypass = 1` and `relu_out < 0`, `shifted` **shall** equal `floor(relu_out / 2^requant_shift)` (for example `−1 >>> 1 = −1`). |

`quant_out` is meaningful only when `quant_valid_out = 1`.

### 6.10 `output_fifo` — Output FIFO / writer

**Function.** Buffers results, absorbs back-pressure, and reports `ofifo_almost_full` to `control_fsm`. Each lane of `data_in` / `data_out` is **signed** INT8 (Section 4.4); the FIFO only moves bits.

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `valid_in` | in | 1 | From `post_processing.quant_valid_out` |
| `data_in` | in | 8 × INT8 | From `post_processing.quant_out` |
| `valid_out` | out | 1 | `count != 0` |
| `ready_out` | in | 1 | |
| `data_out` | out | 64 | Lane `j` at `[8j +: 8]` |
| `ofifo_almost_full` | out | 1 | To `control_fsm` |
| `soft_reset` | in | 1 | Wired directly from `cfg_reg_block` |
| `ofifo_overflow` | out | 1 | Sticky flag, debug |
| `ofifo_empty` | out | 1 | Debug |

**Behavior.** `count` is the single source of truth (5 bits). `wr_ptr`, `rd_ptr` are 4 bits wide (OI-08). `wr_en = valid_in ∧ (count < OFIFO_DEPTH)`; `rd_en = valid_out ∧ ready_out`. `count` is +1 on write only, −1 on read only, unchanged when both. `data_out = fifo_mem[rd_ptr]` (show-ahead, combinational); `data_out` is meaningful only when `valid_out = 1`.

| ID | Requirement |
| --- | --- |
| REQ-OFIFO-01 | A write **shall** occur when `valid_in ∧ count < OFIFO_DEPTH`. When `valid_in ∧ count = OFIFO_DEPTH`, the write **shall** be rejected (even if a read occurs in the same cycle) and `ofifo_overflow` **shall** be set (sticky). |
| REQ-OFIFO-02 | `valid_out = (count ≠ 0)`; `data_out` is the oldest element; words out **shall** follow input order exactly. |
| REQ-OFIFO-03 | `count` **shall** increase by 1 on write only, decrease by 1 on read only, and hold when both or neither occur. |
| REQ-OFIFO-04 | `ofifo_almost_full = (count ≥ OFIFO_DEPTH − PIPE_DELAY_TOTAL)`, by default `count ≥ 7`. |
| REQ-OFIFO-05 | `ofifo_empty = (count = 0)`. |
| REQ-OFIFO-06 | `soft_reset` (synchronous) **shall** clear `wr_ptr`, `rd_ptr`, `count` and `ofifo_overflow`; it has higher priority than a write in the same cycle. |

### 6.11 `control_fsm` — Controller

**Function.** An FSM orchestrating loading, running and pipeline drain; generates the tap counters; generates delayed flags matched to `accumulator_bank` and `bias_mem`; decides stalls. Includes the state `S_LOAD_SKIP` for the skip stream.

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `frame_start` | in | 1 | From `cfg_reg_block` |
| `cfg_kernel_size` | in | 3 | Read directly, not latched |
| `cfg_num_cin_tiles`, `cfg_num_cout_tiles` | in | **4**, **4** | Read directly |
| `cfg_out_h`, `cfg_out_w` | in | `DIM_W` | Read directly |
| `cfg_skip_en` | in | 1 | Read at the exit of `S_LOAD_BIAS` |
| `weight_load_done`, `bias_load_done` | in | 1 | From `weight_mem.load_done`, `bias_mem.load_done` |
| `skip_load_done` | in | 1 | From `skip_mem.load_done` |
| `window_ready` | in | 1 | From `line_buffer` |
| `ofifo_almost_full` | in | 1 | From `output_fifo` |
| `busy`, `done` | out | 1 | To `cfg_reg_block` |
| `tap_rd_en` | out | 1 | To `line_buffer.rd_en`, `weight_mem.rd_en` |
| `oy`, `ox` | out | `DIM_W` | |
| `ky`, `kx` | out | 3, 3 | |
| `cin_tile_cnt`, `cout_tile_cnt` | out | **3**, **3** | |
| `bias_rd_en` | out | 1 | To `bias_mem.rd_en` and (through an AND gate, Section 7.2 #38) `skip_mem.rd_en` |
| `bias_rd_base` | out | `BADDR_W` (**6**) | To `bias_mem.rd_base` |
| `first_in_acc`, `last_in_acc` | out | 1, 1 | To `accumulator_bank.first_in`, `last_in` |

`control_fsm` has **no** `soft_reset` port: `soft_reset` goes straight from `cfg_reg_block` to `output_fifo`. `control_fsm` also does **not** drive `skip_mem.rd_en` directly; that gate lives at the top (DR-04).

**State table.**

| State | `busy` | Action | Exit condition |
| --- | --- | --- | --- |
| `S_IDLE` | 0 | Reset all counters to 0 | `frame_start` → `S_LOAD_WEIGHT` |
| `S_LOAD_WEIGHT` | 1 | Wait for weight load | `weight_load_done` → `S_LOAD_BIAS` |
| `S_LOAD_BIAS` | 1 | Wait for bias load | `bias_load_done ∧ ¬cfg_skip_en` → `S_RUN`; `bias_load_done ∧ cfg_skip_en` → `S_LOAD_SKIP` |
| `S_LOAD_SKIP` | 1 | Wait for skip load | `skip_load_done` → `S_RUN` |
| `S_RUN` | 1 | Every cycle with `¬s_run_stall`: `tap_rd_en = 1`, increment counters | After issuing the last tap of the last group (`¬stall ∧ last_in_kernel ∧ cout_tile = num_cout_tiles−1 ∧ ox = out_w−1 ∧ oy = out_h−1`) → `S_DRAIN` |
| `S_DRAIN` | 1 | No new taps, `drain_cnt` increments by 1 each cycle | `drain_cnt = PIPE_DELAY_TOTAL` → `S_DONE` |
| `S_DONE` | 0 | `done = 1` (1 cycle) | Always → `S_IDLE` |

**Counters.**

| Name | Width | Value range |
| --- | --- | --- |
| `oy_cnt_q`, `ox_cnt_q` | `DIM_W` | `0..out_h−1`, `0..out_w−1` |
| `cout_tile_cnt_q`, `cin_tile_cnt_q` | **3** | `0..num_tiles−1` (maximum 7) |
| `ky_cnt_q`, `kx_cnt_q` | 5 (output port 3) | `0..K−1` (≤ 4) |
| `drain_cnt_q` | 4 | `0..PIPE_DELAY_TOTAL` |

**Counter increment order** (only when `tap_rd_en = 1`):

```text
cin_tile++ ; if == num_cin_tiles-1: cin_tile = 0, kx++
  if kx == K-1: kx = 0, ky++
    if ky == K-1: ky = 0, cout_tile++
      if cout_tile == num_cout_tiles-1: cout_tile = 0, ox++
        if ox == out_w-1: ox = 0, oy++
```

`first_in_kernel = (ky = 0 ∧ kx = 0 ∧ cin_tile = 0)`; `last_in_kernel = (ky = K−1 ∧ kx = K−1 ∧ cin_tile = num_cin_tiles−1)`; `at_group_boundary = first_in_kernel`.

**Stall condition.** `s_run_stall = (at_group_boundary ∧ ofifo_almost_full) ∨ ¬window_ready ∨ oy_settling`, where `oy_settling = 1` in a cycle in which `oy` differs from its value in the previous cycle. A stall cycle issues no tap (`tap_rd_en = 0`) and leaves the counters unchanged. One settling cycle follows every change of `oy`, that is `out_h − 1` per layer.

**Matched delay flags.** Three separate arrays shift unconditionally every cycle, with depth `PIPE_DELAY_TREE`:

```text
first_pipe[0]            = tap_rd_en ∧ first_in_kernel
last_pipe[0]             = tap_rd_en ∧ last_in_kernel
delay_cout_cnt_bias[0]   = cout_tile_cnt_q                 # not gated by tap_rd_en; 3 bits wide per stage
first_in_acc  = first_pipe[PIPE_DELAY_TREE-1]
last_in_acc   = last_pipe[PIPE_DELAY_TREE-1]
bias_rd_en    = last_pipe[PIPE_DELAY_TREE-1]
bias_rd_base  = delay_cout_cnt_bias[PIPE_DELAY_TREE-1] * COUT_TILE      # at most 56, 6 bits
```

`delay_cout_cnt_bias` needs no gating because it shifts in **lockstep** with `last_pipe`: the only useful value is the one pushed in the same cycle as `last_pipe[0] = 1`; the other values only accompany `last_pipe = 0` and are never used.

| ID | Requirement |
| --- | --- |
| REQ-FSM-01 | The FSM **shall** follow exactly the sequence `S_IDLE → S_LOAD_WEIGHT → S_LOAD_BIAS → [S_LOAD_SKIP] → S_RUN → S_DRAIN → S_DONE → S_IDLE`, where `S_LOAD_SKIP` is present only when `cfg_skip_en = 1`, with the exit conditions in the table above; all counters **shall** be 0 from the second cycle of `S_IDLE` onward (they are cleared at the end of the first `S_IDLE` cycle). |
| REQ-FSM-02 | In `S_RUN`, every cycle with `¬s_run_stall` **shall** issue exactly 1 tap in the counter order above, and every cycle with `s_run_stall` **shall** issue none; total taps = `out_h × out_w × num_cout_tiles × K² × num_cin_tiles`. |
| REQ-FSM-03 | `first_in_acc` / `last_in_acc` **shall** appear exactly `PIPE_DELAY_TREE` cycles after the corresponding first / last tap and **only** when that tap was actually issued (`tap_rd_en = 1`). |
| REQ-FSM-04 | `bias_rd_en` **shall** coincide with `last_in_acc`; `bias_rd_base` **shall** equal the `cout_tile` of the group that just ended times `COUT_TILE`, even when two consecutive groups with different `cout_tile` are adjacent (K = 1). |
| REQ-FSM-05 | `ofifo_almost_full` **shall** be evaluated **only** at a group boundary; `window_ready = 0` and the settling condition of REQ-FSM-10 are evaluated in every cycle of `S_RUN`. The FSM **shall not** stop in the middle of a group because of the FIFO. |
| REQ-FSM-06 | `S_DRAIN` **shall** last `PIPE_DELAY_TOTAL + 1` cycles (`drain_cnt` from 0 to `PIPE_DELAY_TOTAL`). When `done = 1`, the final result **shall** already be written into `output_fifo`. |
| REQ-FSM-07 | `busy = 1` from `S_LOAD_WEIGHT` through the end of `S_DRAIN` (including `S_LOAD_SKIP` if present), 0 in `S_IDLE` and `S_DONE`; `done` is a 1-cycle pulse in `S_DONE`. `done` means *all results have entered `output_fifo`*, **not** that the FIFO has been fully drained. |
| REQ-FSM-08 | `cfg_kernel_size`, `cfg_num_cin_tiles`, `cfg_num_cout_tiles`, `cfg_out_h`, `cfg_out_w` are read **directly** throughout `S_RUN`, and `cfg_skip_en` is read at the exit of `S_LOAD_BIAS`; they **shall** not change during a run (REQ-SYS-06). |
| REQ-FSM-09 | When `cfg_skip_en = 0`, the FSM **shall not** enter `S_LOAD_SKIP`, and `skip_load_done` **shall not** affect the state. |
| REQ-FSM-10 | In `S_RUN`, no tap **shall** be issued in a cycle in which `oy` differs from its value in the previous cycle. Each layer therefore contains exactly `out_h − 1` settling cycles; they change neither the number nor the order of taps (REQ-FSM-02). |

### 6.12 `skip_mem` — Skip (residual) memory

**Function.** Stores `out_h × out_w × num_cout_tiles` skip words of the layer (at most `SKIP_DEPTH = 2 048` words × 64 bits), loaded as a stream before the run, read sequentially each time a group result is available (DR-04).

**Ports.**

| Port | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `frame_start` | in | 1 | From `cfg_reg_block` |
| `valid_in`, `ready_in` | in, out | 1 | `ready_in` is always 1 |
| `data_in` | in | 64 | 1 skip word (Section 2.4) |
| `last_in` | in | 1 | Marks the last word |
| `load_done` | out | 1 | Pulse reporting load complete |
| `rd_en` | in | 1 | = `bias_rd_en ∧ cfg_skip_en` (Section 7.2 #38) |
| `rd_valid` | out | 1 | = `rd_en` delayed by 1 cycle |
| `rd_skip` | out | 8 × INT8 | `[COUT_TILE-1:0]` |

**Behavior.** Loading is the same as `weight_mem`: every cycle with `valid_in = 1` write `data_in` into `mem[wr_ptr]` and increment `wr_ptr`; after `last_in`, `wr_ptr` returns to 0; `frame_start` returns `wr_ptr` to 0. Read: every cycle with `rd_en = 1`, capture `rd_skip <= mem[rd_ptr]` and then increment `rd_ptr` by 1; `frame_start` returns `rd_ptr` to 0; `rd_skip` is meaningful only when `rd_valid = 1`. Because group results exit **in issue order** (Section 2.2), the `g`-th word of the load stream corresponds to the `g`-th group without needing an address from the FSM.

| ID | Requirement |
| --- | --- |
| REQ-SKIP-01 | `ready_in` **shall** always be 1; each cycle with `valid_in = 1` **shall** write `data_in` into `mem[wr_ptr]` and then increment `wr_ptr`; after the word with `last_in`, `wr_ptr` **shall** return to 0. |
| REQ-SKIP-02 | `frame_start` **shall** return both `wr_ptr` and `rd_ptr` to 0. |
| REQ-SKIP-03 | `load_done = valid_in ∧ ready_in ∧ last_in` (combinational, a pulse in exactly the cycle the last word is received). |
| REQ-SKIP-04 | `rd_en = 1` in cycle T **shall** give `rd_valid = 1` and `rd_skip = mem[rd_ptr]` (the value of `rd_ptr` at T) in cycle T+1, and then `rd_ptr` increments by 1; `rd_en = 0` in cycle T **shall** give `rd_valid = 0` in T+1 and **shall not** change `rd_ptr`. |
| REQ-SKIP-05 | `rd_skip[j]` **shall** equal bits `[8j +: 8]` of the word read. |
| REQ-SKIP-06 | The g-th `rd_en` of a layer (g = 0, 1, 2, …) **shall** return the g-th loaded word (counting from 0), that is the word of group g in the `(oy, ox, cout_tile)` order of Section 2.2. |

**Constraints.** Reading an address not loaded in the current load, or `rd_ptr ≥ SKIP_DEPTH`, is undefined (OI-17). The memory array has no reset (Section 0.5). `frame_start` does not clear contents. Load only when `skip_en = 1` (REQ-SYS-13, REQ-SYS-14).

---

## 7. Top-level integration (`conv_accel_top`) and control flow

This section specifies the integration of the modules of Section 6 into `conv_accel_top`.

### 7.1 Ports of `conv_accel_top`

| Name | Dir | Width | Description |
| --- | --- | --- | --- |
| `clk`, `rst_n` | in | 1 | |
| `cfg_addr`, `cfg_wdata`, `cfg_wen`, `cfg_ren` | in | 8, 32, 1, 1 | APB-lite bus |
| `cfg_rdata` | out | 32 | |
| `wload_valid`, `wload_data`, `wload_last` | in | 1, 512, 1 | Weight stream |
| `wload_ready` | out | 1 | |
| `bload_valid`, `bload_data`, `bload_last` | in | 1, 32, 1 | Bias stream |
| `bload_ready` | out | 1 | |
| `skip_valid`, `skip_data`, `skip_last` | in | 1, 64, 1 | Skip stream |
| `skip_ready` | out | 1 | |
| `in_valid`, `in_data` | in | 1, **512** | Pixel stream |
| `in_ready` | out | 1 | |
| `out_ready` | in | 1 | Output back-pressure |
| `out_valid`, `out_data` | out | 1, 64 | Output stream |
| `busy`, `done`, `error` | out | 1 | `busy` = `control_fsm.busy`; `done` = `control_fsm.done` (a 1-cycle **pulse**; the latched version is `STATUS.DONE`); `error` = `cfg_error` |

### 7.2 Wiring table

Row numbers are stable and are referenced by other documents.

| # | Source | Destination | Notes |
| --- | --- | --- | --- |
| 1 | `cfg_addr`, `cfg_wdata`, `cfg_wen`, `cfg_ren`, `cfg_rdata` | `cfg_reg_block` `addr`, `wdata`, `wen`, `ren`, `rdata` | |
| 2 | `control_fsm.busy` | `cfg_reg_block.busy_in`, `busy` | |
| 3 | `control_fsm.done` | `cfg_reg_block.done_in`, `done` | |
| 4 | `cfg_reg_block.cfg_error` | `error` | |
| 5 | `cfg_reg_block.frame_start` | `control_fsm`, `weight_mem`, `bias_mem`, `line_buffer` (`frame_start`) | For `skip_mem` see #41 |
| 6 | `cfg_reg_block.soft_reset` | `output_fifo.soft_reset` | **Direct**, not through `control_fsm` |
| 7 | `cfg_kernel_size` | `control_fsm`, `weight_mem`, `line_buffer` | |
| 8 | `cfg_num_cin_tiles` | `control_fsm`, `weight_mem` | 4 bits |
| 9 | `cfg_num_cout_tiles`, `cfg_out_h`, `cfg_out_w` | `control_fsm` | `cfg_num_cout_tiles` is 4 bits |
| 10 | `cfg_in_height`, `cfg_in_width`, `cfg_stride`, `cfg_pad_top`, `cfg_pad_left` | `line_buffer` | |
| 11 | `cfg_requant_shift` | `post_processing.requant_shift` | See REQ-SYS-07 |
| 12 | `wload_valid`, `wload_data`, `wload_last` | `weight_mem.valid_in`, `data_in`, `last_in` | `weight_mem.ready_in` → `wload_ready` |
| 13 | `weight_mem.load_done` | `control_fsm.weight_load_done` | |
| 14 | `bload_valid`, `bload_data`, `bload_last` | `bias_mem.valid_in`, `data_in`, `last_in` | `bias_mem.ready_in` → `bload_ready` |
| 15 | `bias_mem.load_done` | `control_fsm.bias_load_done` | |
| 16 | `in_valid`, `in_data` | `line_buffer.valid_in`, `data_in` | `line_buffer.ready_in` → `in_ready`; `in_data` is 512 bits |
| 17 | `control_fsm.tap_rd_en` | `line_buffer.rd_en`, `weight_mem.rd_en` | |
| 18 | `control_fsm.oy`, `ox` | `line_buffer.oy`, `ox` | |
| 19 | `control_fsm.ky`, `kx`, `cin_tile_cnt` | `line_buffer`, `weight_mem` | `cin_tile_cnt` is 3 bits |
| 20 | `control_fsm.cout_tile_cnt` | `weight_mem.cout_tile_cnt` | 3 bits |
| 21 | `line_buffer.window_ready` | `control_fsm.window_ready` | |
| 22 | `line_buffer.rd_data` | `pe_array.act_in` | |
| 23 | `weight_mem.rd_weight` | `pe_array.weight_in` | |
| 24 | `line_buffer.buf_rd_valid` **AND** `weight_mem.rd_valid` | `pe_array.valid_in` | Both flags have the same 1-cycle latency; AND so that valid is issued only when both data are ready |
| 25 | `pe_array.product_out`, `valid_out` | `adder_tree.pe_in`, `pe_valid_in` | |
| 26 | `adder_tree.tree_out`, `tree_out_valid` | `accumulator_bank.tree_in`, `tree_valid_in` | |
| 27 | `control_fsm.first_in_acc`, `last_in_acc` | `accumulator_bank.first_in`, `last_in` | |
| 28 | `control_fsm.bias_rd_en`, `bias_rd_base` | `bias_mem.rd_en`, `rd_base` | `rd_base` is 6 bits |
| 29 | `accumulator_bank.acc_out`, `acc_out_valid` | `post_processing.acc_in`, `acc_valid_in` | `acc_valid_in` is taken **only** from `acc_out_valid` |
| 30 | `bias_mem.rd_bias` | `post_processing.bias_in` | **Direct**, not through `control_fsm`. `bias_mem.rd_valid` is not wired into the datapath; it **should** be used to assert `rd_valid == acc_out_valid` |
| 31 | `post_processing.quant_out`, `quant_valid_out` | `output_fifo.data_in`, `valid_in` | |
| 32 | `output_fifo.valid_out`, `data_out`; `out_ready` | `out_valid`, `out_data`; `output_fifo.ready_out` | |
| 33 | `output_fifo.ofifo_almost_full` | `control_fsm.ofifo_almost_full` | |
| 34 | `output_fifo.ofifo_overflow`, `ofifo_empty` | (debug) | Need not be brought out to ports |
| 35 | `skip_valid`, `skip_data`, `skip_last` | `skip_mem.valid_in`, `data_in`, `last_in` | `skip_mem.ready_in` → `skip_ready` |
| 36 | `skip_mem.load_done` | `control_fsm.skip_load_done` | |
| 37 | `cfg_reg_block.cfg_skip_en` | `control_fsm.cfg_skip_en`, `post_processing.skip_en` | |
| 38 | `control_fsm.bias_rd_en` **AND** `cfg_reg_block.cfg_skip_en` | `skip_mem.rd_en` | The AND gate sits at the top. When `skip_en = 0`, `skip_mem` **shall not** be read |
| 39 | `skip_mem.rd_skip` | `post_processing.skip_in` | **Direct**, not through `control_fsm`. `skip_mem.rd_valid` is not wired into the datapath; it **should** be used to assert `rd_valid == acc_out_valid` when `skip_en = 1` |
| 40 | `cfg_reg_block.cfg_relu_bypass`, `cfg_skip_shift` | `post_processing.relu_bypass`, `skip_shift` | See REQ-SYS-07 |
| 41 | `cfg_reg_block.frame_start` | `skip_mem.frame_start` | |

| ID | Requirement |
| --- | --- |
| REQ-SYS-11 | `conv_accel_top` **shall** wire all of Table 7.2 correctly, especially the direct paths (#6, #30, #39), the source of `acc_valid_in` (#29) and the AND gate on `skip_mem.rd_en` (#38). |
| REQ-SYS-12 | Every parameter with a constraint in Section 3.1 **shall** be passed consistently to all instances. |

### 7.3 Host control flow

| Step | Action | Condition |
| --- | --- | --- |
| 1 | Reset | Release `rst_n` synchronously to `clk` (REQ-SYS-04) |
| 2 | Write `LAYER_CFG0`, `LAYER_CFG1`, `LAYER_CFG2`, `REQUANT_CFG`, **`POST_CFG`** | `BUSY = 0` (REQ-SYS-06) |
| 3 | Read `STATUS` | `ERROR` **shall** be 0; if 1, fix the configuration |
| 4 | (Optional) write `CTRL.SOFT_RESET` to clear `output_fifo` | `BUSY = 0` |
| 5 | Write `CTRL.START = 1` | `BUSY = 0`, `ERROR = 0` (REQ-SYS-05) |
| 6 | Load weights through `wload_*` | The first word **shall not** come earlier than the cycle after the `START` write. In increasing address order (Section 2.3), `wload_last` on the final word. |
| 7 | Load biases through `bload_*` | The word with `bload_last` **shall not** be accepted before the cycle after the last weight word is accepted (OI-06). |
| 8 | If `skip_en = 1`: load skip through `skip_*` | Exactly `out_h × out_w × num_cout_tiles` words, in output-word order (REQ-SYS-13). The word with `skip_last` **shall not** be accepted before the cycle after the last bias word is accepted (OI-06, OI-17). If `skip_en = 0`, **do not** load. |
| 9 | Load pixels through `in_*` | Not earlier than the cycle after the `START` write (a pixel presented in the `START` cycle is discarded). In raster order, obeying `in_ready`. **May** overlap with steps 6, 7 and 8. |
| 10 | Receive output through `out_*` | At any time. Holding `out_ready = 0` fills the FIFO and `control_fsm` stalls by itself. |
| 11 | Wait for `STATUS.DONE = 1`, then drain the data still in the FIFO | The total number of words received **shall** equal `out_h × out_w × num_cout_tiles` |

Between two layers: repeat from step 2, rewriting only the registers that changed. For a layer with `skip_en = 0`, `POST_CFG` **shall** be rewritten with `skip_en = 0` if the previous layer set it to 1.

### 7.4 Mapping ResNet-8 onto CONVX

This section describes how the host runs ResNet-8 as 9 layer runs (Table 1.4.2). Registers not listed (`requant_shift`, `skip_shift`) are determined by the quantization flow according to QC-02 … QC-04.

| Run | Layer | `kernel_size` | `stride` | `pad_mode` | `in_channels` → `out_channels` | `in_height × in_width` | `relu_bypass` | `skip_en` | Input source | Skip source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | conv1 | 3 | 1 | SAME | 3 → 16 | 32×32 | 0 | 0 | CIFAR-10 image | |
| 2 | S1.a | 3 | 1 | SAME | 16 → 16 | 32×32 | 0 | 0 | Output of run 1 | |
| 3 | S1.b | 3 | 1 | SAME | 16 → 16 | 32×32 | 0 | 1 | Output of run 2 | Output of run 1 |
| 4 | S2.sc | 1 | 2 | SAME | 16 → 32 | 32×32 | **1** | 0 | Output of run 3 | |
| 5 | S2.a | 3 | 2 | SAME | 16 → 32 | 32×32 | 0 | 0 | Output of run 3 | |
| 6 | S2.b | 3 | 1 | SAME | 32 → 32 | 16×16 | 0 | 1 | Output of run 5 | Output of run 4 |
| 7 | S3.sc | 1 | 2 | SAME | 32 → 64 | 16×16 | **1** | 0 | Output of run 6 | |
| 8 | S3.a | 3 | 2 | SAME | 32 → 64 | 16×16 | 0 | 0 | Output of run 6 | |
| 9 | S3.b | 3 | 1 | SAME | 64 → 64 | 8×8 | 0 | 1 | Output of run 8 | Output of run 7 |

After run 9: the host performs the 8×8 average pool and the 10-class fully-connected layer (OI-15).

**Host work between layers.**

1. **Pixel packing.** The output of a layer is a sequence of 64-bit words, `num_cout_tiles` words per pixel. The input pixel of the next layer is 512 bits: the word of `cout_tile t` goes at bits `[64t +: 64]` (Section 2.4); unused tiles are 0.
2. **Zero-pad channels.** The input image of run 1 has only 3 channels: channels 3 … 63 **shall** be 0 (REQ-SYS-10); the spare weight lanes are also 0.
3. **Reuse an output as skip.** A skip word has the same layout and order as an output word (Section 2.4), so the outputs of runs 1, 4, 7 are reloaded verbatim through the `skip_*` stream in runs 3, 6, 9, with no reordering.
4. **Use one output twice.** The output of run 3 is the input of both run 4 and run 5; the output of run 6 is the input of both run 7 and run 8. The host **shall** keep it and load it twice.
5. **Storage to keep.** The largest are the outputs of runs 1 and 2 (2 048 64-bit words each) while run 3 executes. CONVX has no DMA, so this is host memory.

**Suggested run order.** Execute runs 1 … 9 in table order; run 4 **shall** run before run 6 and run 7 **shall** run before run 9 because they supply the skip.

---

## 8. Cycle-by-cycle example

**Configuration.** `K = 3`, `stride = 1`, `VALID`, `in_channels = out_channels = 8` (`num_cin_tiles = num_cout_tiles = 1`), 5×5 image, `skip_en = 0`, `relu_bypass = 0`. Result `out_h = out_w = 3`; each group has 9 taps; there are 9 groups in 3 output rows.

**Assumption.** Taps are issued continuously, except for the settling cycle of REQ-FSM-10 after each change of `oy`. The row-load stall of Section 5.6 and the `output_fifo` stall are ignored. Cycle 1 is the cycle in which the first tap of pixel 0 is issued.

Pixel `p` (0..8) starts its 9 taps at cycle `1 + 9p + ⌊p/3⌋` (one settling cycle before pixels 3 and 6). Every milestone of pixel 0 below is shifted by `9p + ⌊p/3⌋` cycles for pixel `p`.

| Cycle (pixel 0) | Event |
| --- | --- |
| 1 | First tap `(ky=0, kx=0, cin=0)` issued; `tap_rd_en = 1` |
| 2 – 8 | Next taps issued, in order `(0,1,0)` … `(2,1,0)` |
| 6 | First tap reaches `accumulator_bank`: `tree_valid_in = 1`, `first_in_acc = 1` (clears acc) |
| 9 | Last tap `(2,2,0)` issued, `last_in_kernel = 1`; **T = 9** |
| 10 | First tap of pixel 1 issued |
| 14 | **T+5**: last tap reaches `accumulator_bank`: `last_in_acc = 1`; `bias_rd_en = 1`, `bias_rd_base = 0` |
| 15 | **T+6**: `acc_out_valid = 1`; `bias_mem.rd_valid = 1`; `post_processing.acc_valid_in = 1` |
| 16 | **T+7**: ADD_BIAS stage done (`bias_in_done`) |
| 17 | **T+8**: RELU stage done (`relu_done`) |
| 18 | **T+9**: `quant_valid_out = 1`, `quant_out` of pixel 0 |
| 19 | **T+10**: `output_fifo.valid_out = 1` |

**Last pixel (`p = 8`, shift of 74 cycles).**

| Cycle | Event |
| --- | --- |
| 83 | Last tap of the last group; `S_RUN` ends |
| 84 – 93 | `S_DRAIN`, `drain_cnt` from 0 to 9 (10 cycles) |
| 92 | `quant_valid_out` of pixel 8 |
| 93 | `output_fifo.valid_out` of pixel 8 |
| 94 | `S_DONE`, `done = 1` |
| 95 | `STATUS.DONE` reads 1; FSM returns to `S_IDLE` |

`S_RUN` takes 83 cycles (81 taps and 2 settling cycles) and `S_DRAIN` takes 10 cycles. Steady-state throughput is 1 tap per cycle, that is 1 pixel every 9 cycles when there is no stall.

**Sub-example: same configuration but `skip_en = 1`.** The skip milestones follow `bias_rd_en`: at cycle 14 (T+5) `skip_mem.rd_en = bias_rd_en ∧ cfg_skip_en = 1`; at cycle 15 (T+6) `skip_mem.rd_valid = 1` and `rd_skip` is skip word 0 (REQ-SKIP-06), in exactly the same cycle as `acc_valid_in`. Pixel `p` reads skip word `p` at cycle `14 + 9p + ⌊p/3⌋`. All later milestones (T+7 … T+10) are unchanged from the table above.

---

## 9. Design limitations and host obligations

This section is the only place that lists the limitations of the design, the obligations it places on the host, and the analyses that are still pending. Level: **High** (incorrect results within the supported scope if the item is not respected), **Medium** (incorrect results or a hang if the host procedure is not followed or a protection is missing), **Low** (capacity, performance or presentation limit). Kind: **Host obligation**, **Design limitation** or **Pending analysis**.

| ID | Level | Kind | Module | Title |
| --- | --- | --- | --- | --- |
| OI-03 | Medium | Host obligation | `cfg_reg_block` | `START` while a run is in progress |
| OI-04 | Medium | Host obligation | `cfg_reg_block`, `control_fsm`, `post_processing` | Configuration writes while `BUSY = 1` |
| OI-06 | Medium | Host obligation | `control_fsm`, `weight_mem`, `bias_mem`, `skip_mem` | Load order and the `load_done` pulse |
| OI-07 | Medium | Design limitation | `output_fifo`, `control_fsm` | The `almost_full` threshold has no spare margin |
| OI-08 | Low | Design limitation | `output_fifo` | Fixed pointer widths |
| OI-09 | Low | Design limitation | `adder_tree` | Written for `CIN_TILE = 8` |
| OI-10 | Low | Design limitation | `line_buffer` | `MAX_DIM` a power of 2, `K_MAX = 5` fixed |
| OI-12 | Low | Design limitation | `line_buffer` | Row loading and computation do not overlap |
| OI-13 | Low | Design limitation | `post_processing` | Floor only, no round-to-nearest |
| OI-14 | Medium | Pending analysis | `post_processing` | 3-input adder with a left shift in a single stage |
| OI-15 | Low | Design limitation | top, host | Pooling, FC, pixel packing and feature-map memory are outside CONVX |
| OI-16 | Medium | Pending analysis | workload | ResNet-8 structure and quantized accuracy not established |
| OI-17 | Medium | Host obligation | `skip_mem`, `control_fsm` | Load obligations of the skip stream |
| OI-18 | Low | Pending analysis | whole design | No synthesis data (area, timing, power) |

### OI-03: `START` while a run is in progress

`frame_start = wen ∧ addr = CTRL ∧ wdata[0] ∧ ¬cfg_error`; `busy_in` is not part of the condition. A `START` written while a run is in progress (or in exactly the `S_DONE` cycle) resets the write pointers and re-latches the configuration of `weight_mem`, `bias_mem`, `line_buffer` and `skip_mem`, while `control_fsm` ignores `frame_start` outside `S_IDLE`. In the `S_DONE` cycle, `frame_start` also clears `DONE` before it can be set. The host **shall** follow REQ-SYS-05.

### OI-04: Configuration writes while `BUSY = 1`

`control_fsm` reads `cfg_kernel_size`, `cfg_num_*` and `cfg_out_*` directly, and `post_processing` reads `cfg_requant_shift`, `cfg_relu_bypass`, `cfg_skip_en` and `cfg_skip_shift` directly; there is no shadow copy. `weight_mem` and `line_buffer` latch their configuration at `frame_start`. A write while `BUSY = 1` therefore gives inconsistent loops or results. The host **shall** follow REQ-SYS-06 and REQ-SYS-07.

### OI-06: Load order and the `load_done` pulse

`weight_load_done`, `bias_load_done` and `skip_load_done` are 1-cycle pulses that `control_fsm` samples only in the matching wait state. If the last word of a stream is accepted before the FSM enters that wait state (loading before `START`, bias finishing before weights, or skip finishing before bias), the pulse is not seen and the FSM stays in the wait state. `weight_mem`, `bias_mem` and `skip_mem` accept data in every state because `ready_in = 1`. The host **shall** follow REQ-SYS-08 and Section 7.3.

### OI-07: The `almost_full` threshold has no spare margin

`ofifo_almost_full = (count ≥ 7)` (REQ-OFIFO-04). The worst case is a 1-tap group (`K = 1`, `num_cin_tiles = 1`, `num_cout_tiles = 1`): one group per cycle, so when the flag rises at most `PIPE_DELAY_TOTAL = 9` results are in flight while `16 − 7 = 9` slots remain. This is exactly enough, with no spare. Any additional pipeline stage between `control_fsm` and `output_fifo`, or any change of `PIPE_DELAY_TOTAL` or `OFIFO_DEPTH`, requires the threshold to be derived again. ResNet-8 has a shortest group of 2 taps (run 4), so it does not reach the 1-tap worst case. REQ-SYS-09 states the resulting requirement.

### OI-08: Fixed `output_fifo` pointer widths

`wr_ptr` and `rd_ptr` are `[3:0]` and `count` is `[4:0]`: valid only for `OFIFO_DEPTH = 16`.

### OI-09: `adder_tree` is written for `CIN_TILE = 8`

The adder tree lists every branch by hand even though a `CIN_TILE` parameter exists. Using a different `CIN_TILE` requires a generated tree and an update of the latency (`PIPE_DELAY_TREE`). This limits the tile-size exploration in Section 1.4.3: the 4×4 and 16×16 configurations are analyses, not existing designs.

### OI-10: Assumptions in `line_buffer`

`row_addr` uses a shift, so `MAX_DIM` must be a power of 2; the write-row pointer `wr_y` has the `K_MAX` period hard-wired. Changing `MAX_DIM` or `K_MAX` requires reviewing these two places. The reduced R8 configuration (Section 1.4.4: `K_MAX = 3`, `MAX_DIM = 32`) is feasible only after this review.

### OI-12: Row loading and computation do not overlap

Because `ready_in = !window_ready`, `line_buffer` accepts no pixels while an output row is being computed. The cost is roughly `stride × in_width` cycles per output row. For ResNet-8 this is estimated at 2.9% of total cycles but up to 50% at S2.sc (Table 1.4.2b). Possible extensions: ping-pong row buffers, and double-buffering the weights of the next layer.

### OI-13: Floor only

Requantization uses a right shift (floor), not adding `2^(shift−1)`. Matching a framework that uses round-to-nearest requires a change of Section 4.2, of the implementation and of the reference model together. With `relu_bypass = 1`, floor also applies to negative numbers (rounding toward −∞).

### OI-14: 3-input adder with a left shift in a single stage

DR-05 places `acc + bias + (skip <<< skip_shift)` in the existing ADD_BIAS stage to keep `PIPE_DELAY_TOTAL = 9`. The combinational path consists of a 5-bit left shifter (up to 23) followed by a three-operand 33-bit addition; there is no timing data yet. If the path is split into two stages (shift the skip, then add), `PIPE_DELAY_TOTAL` becomes 10 and Sections 5.2 and 5.3, REQ-FSM-06 and REQ-OFIFO-04 change together. The decision depends on synthesis data (OI-18).

### OI-15: Pooling, FC and pixel packing are outside CONVX

ResNet-8 needs an 8×8 average pool and a 10-class FC layer after run 9, plus packing output words into input pixels and keeping the feature maps between layers (Section 7.4). CONVX has no DMA or feature-map memory; all of it is done by the host. The real network throughput therefore depends on the host, and the figure of 206 848 cycles is only the compute part of CONVX.

### OI-16: ResNet-8 structure and quantized accuracy not established

(a) The ResNet-8 structure in Section 1.4.1 follows the MLPerf Tiny version but has not been cross-checked against a specific model (channel counts, ReLU positions, shortcut type). (b) No quantized model satisfying QC-01 … QC-07 (power-of-2 scales, 7-bit activations, floor) exists yet, so the post-quantization accuracy on CIFAR-10 is unknown. (c) Because there is only one `requant_shift` per layer, results cannot be compared bit-exact with a reference TFLite model; the golden model is written independently per Section 4.2.

### OI-17: Load obligations of the skip stream

- `SKIP_DEPTH = 2 048` equals exactly the need of run 3 (`32 × 32 × 2`); a layer that would need more is rejected by `cfg_error` (REQ-CFG-06).
- Extension of OI-06: when `skip_en = 1`, the host loads exactly the specified number of words, with `skip_last` on the last one. Otherwise the FSM stays in `S_LOAD_SKIP`, which has no timeout.
- Reading beyond the loaded data, or `rd_ptr ≥ SKIP_DEPTH`, is undefined (Section 6.12).
- The gate `bias_rd_en ∧ cfg_skip_en` is part of the top-level wiring (Table 7.2 #38).

### OI-18: No synthesis data

Every number in Section 1.4 is computed from formulas. There is no area, maximum frequency or power, so the choice of the 8×8 tile, the memory configuration (1.6 Mbit full or 478 Kbit reduced) and the decision in OI-14 cannot yet be confirmed by PPA.

### Retired identifiers

| ID | Disposition |
| --- | --- |
| OI-01 | Retired: `conv_accel_top` is specified in Section 7. |
| OI-02 | Retired: superseded by REQ-FSM-10 (settling cycle after each change of `oy`). |
| OI-05 | Retired: covered by REQ-CFG-06 (`VALID` image smaller than the kernel). |
| OI-11 | Retired: editorial points, no longer tracked. |

---

## Appendix A: Changes relative to v3.0 (informative)

### A.1 By module

| Module | Change | Impact |
| --- | --- | --- |
| `cfg_reg_block` | Added the `POST_CFG` register (0x18) and 3 output ports; `cfg_num_*_tiles` 3 → 4 bits; added the error condition `skip_shift > 23`; `MAX_CIN/COUT` 32 → 64 | Medium |
| `weight_mem` | `DEPTH` 400 → 1 600, `ADDR_W` 9 → 11; `cfg_num_cin_tiles` 4 bits; `cout_tile_cnt`, `cin_tile_cnt` 3 bits | Small (parameters, widths) |
| `bias_mem` | `DEPTH` 32 → 64; `rd_base` 5 → 6 bits | Small |
| `skip_mem` | **New module** (Section 6.12) | New |
| `line_buffer` | Pixel 256 → 512 bits; `cin_tile_cnt` 3 bits | Small |
| `pe`, `pe_array`, `adder_tree` | Unchanged | None |
| `accumulator_bank` | No functional change; the largest bound doubles (Section 4.3) | None |
| `post_processing` | Added `skip_in`, `skip_en`, `skip_shift`, `relu_bypass`; skip addition in stage 1; ReLU can be bypassed; arithmetic shift; two-sided saturation | Medium |
| `output_fifo` | No functional change; lanes are now signed | None |
| `control_fsm` | Added the `S_LOAD_SKIP` state, the `cfg_skip_en` and `skip_load_done` ports; counters 2 → 3 bits; `BADDR_W` 5 → 6; `cfg_num_*` 4 bits | Medium |
| `conv_accel_top` | Added the `skip_*` stream, 512-bit `in_data`, wiring #35 – #41 | New |

### A.2 By REQ-ID

| Category | IDs |
| --- | --- |
| Added | REQ-SYS-13, 14; REQ-CFG-09; REQ-SKIP-01 … 06; REQ-POST-08 … 11; REQ-FSM-09 |
| Changed content | REQ-SYS-01, 06, 07, 08, 11; REQ-CFG-01, 02, 06, 07; REQ-POST-01, 04, 05; REQ-FSM-01, 07, 08 |
| Unchanged | Every other REQ-ID of v3.0 (including REQ-OFIFO-01 … 06, REQ-WMEM, REQ-BMEM, REQ-LBUF, REQ-PE, REQ-PEA, REQ-TREE, REQ-ACC) |
| Newly added (not REQs) | DR-01 … 09 (Section 1.4.5); QC-01 … 07 (Section 4.5); OI-14 … 18 (Section 9) |
