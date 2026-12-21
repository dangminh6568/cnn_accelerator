// Wrapper cho cocotb: lam phang cong data_in (mang khong dong goi) thanh 64 bit; con tro / dem / bo nho doc qua phan cap (dut.dut.*)
module output_fifo_wrap (
    input  logic clk, rst_n, valid_in,
    input  logic [63:0] data_in_flat,
    output logic valid_out,
    input  logic ready_out,
    output logic [63:0] data_out,
    output logic ofifo_almost_full,
    input  logic soft_reset,
    output logic ofifo_overflow, ofifo_empty
);
    logic signed [7:0] din [7:0];
    genvar i;
    generate for (i = 0; i < 8; i++) begin : g
        assign din[i] = data_in_flat[8*i +: 8];
    end endgenerate
    output_fifo dut (.clk(clk), .rst_n(rst_n), .valid_in(valid_in), .data_in(din), .valid_out(valid_out), .ready_out(ready_out),
                     .data_out(data_out), .ofifo_almost_full(ofifo_almost_full), .soft_reset(soft_reset),
                     .ofifo_overflow(ofifo_overflow), .ofifo_empty(ofifo_empty));
endmodule
