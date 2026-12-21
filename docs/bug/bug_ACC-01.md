# BUG-ACC-01: `accumulator_bank` loses the sign extension of `tree_in` when accumulating

| Item | Content |
| --- | --- |
| Severity | **High**: functionally wrong within the supported scope (every layer with negative products) |
| Module | `accumulator_bank.sv`, the `acc_reg` update line |
| Violates | REQ-ACC-01 ("sign-extended"), REQ-ACC-02 |
| Found by | ACC-01 (the first test); SVA-C3; confirmed on Icarus and Verilator |

## Faulty code
```systemverilog
acc_reg[j] <= (first_in ? '0 : acc_reg[j]) + tree_in[j];
```

## Root cause
`'0` (an unsized literal) is **unsigned**. The conditional operator is signed only when **both** branches are signed, so `(first_in ? '0 : acc_reg[j])` becomes unsigned and drags the whole addition to unsigned. `tree_in[j]` (20-bit signed) is **zero-extended** to 32 bits. Every negative `tree_in` adds an extra 2^20 = 1 048 576 to `acc_reg`.

## Minimal reproduction
Tap 1: `tree_in[0] = -1`, `first_in = 1`, `last_in = 0`. Tap 2: `tree_in[0] = 0`, `last_in = 1`.
- Expected: `acc_out[0] = -1`. Actual (Icarus): **1 048 575**.
- Error formula: `acc_out = correct + 2^20 × (number of negative taps that are not the last tap)`.
- The `acc_out` branch (`acc_reg + tree_in`, both signed) is correct; so **a 1-tap group is still correct**, and the last tap itself, when negative, is not given the extra amount, which makes the defect hard to see with positive samples.

## Consequence
Every group with at least one negative tap that is not the last gives a wrong `acc_out` by a multiple of 1 048 576. After a typical `requant_shift`, the INT8 output is wrong or saturated. With signed PE products (negative weights are common) the defect almost certainly occurs in every real layer.

## Fix (verified in `rtl_fix/accumulator_bank_fixed.sv`)
```systemverilog
localparam logic signed [ACC_WIDTH-1:0] ACC_ZERO = '0;
acc_reg[j] <= (first_in ? ACC_ZERO : acc_reg[j]) + tree_in[j];
```
The fix passes 5 seeds in both environments. The original RTL in `rtl/` is **kept unchanged** as evidence.

## Why it is hard to see
- Tests with positive values, or 1-tap groups, are still correct.
- `adder_tree` and `pe` (already signed off) are both correct; the defect sits exactly at the block boundary.
- `verilator --lint-only -Wall` reports only WIDTHEXPAND (on both the correct and the faulty line) and says nothing about sign: lint is not enough.
