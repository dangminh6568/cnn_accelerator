// Wrapper phang hoa cong mang cho cocotb/Icarus.
// LUU Y: mang unpacked phai khai bao CUNG dai chi so [7:0] nhu DUT: Verilator noi theo VI TRI,
// Icarus noi theo CHI SO; khai bao lech dai se dao lane o Verilator (da gap, xem bao cao).
// Cong debug (dbg_*) doc tham chieu phan cap vao DUT: neu doi ten sum / relu_out /
// bias_in_done / relu_done trong RTL thi wrapper khong bien dich (loi to, khong am tham).
module post_processing_wrap (
    input  logic         clk,
    input  logic         rst_n,
    input  logic         acc_valid_in,
    input  logic [255:0] acc_flat,
    input  logic [255:0] bias_flat,
    input  logic [63:0]  skip_flat,
    input  logic         skip_en,
    input  logic [4:0]   skip_shift,
    input  logic         relu_bypass,
    input  logic [4:0]   requant_shift,
    output logic [63:0]  quant_flat,
    output logic         quant_valid_out,
    // debug (tang trong)
    output logic [263:0] dbg_sum_flat,
    output logic [263:0] dbg_relu_flat,
    output logic         dbg_v1,
    output logic         dbg_v2
);
    wire signed [31:0] acc_a  [7:0];
    wire signed [31:0] bias_a [7:0];
    wire signed [7:0]  skip_a [7:0];
    wire signed [7:0]  q_a    [7:0];

    genvar g;
    generate
        for (g = 0; g < 8; g++) begin : l
            assign acc_a[g]  = acc_flat [g*32 +: 32];
            assign bias_a[g] = bias_flat[g*32 +: 32];
            assign skip_a[g] = skip_flat[g*8  +: 8];
            assign quant_flat[g*8 +: 8] = q_a[g];
            assign dbg_sum_flat [g*33 +: 33] = dut.sum[g];
            assign dbg_relu_flat[g*33 +: 33] = dut.relu_out[g];
        end
    endgenerate

    assign dbg_v1 = dut.bias_in_done;
    assign dbg_v2 = dut.relu_done;

    post_processing dut (
        .clk(clk), .rst_n(rst_n),
        .acc_valid_in(acc_valid_in),
        .acc_in(acc_a), .bias_in(bias_a), .skip_in(skip_a),
        .skip_en(skip_en), .skip_shift(skip_shift),
        .relu_bypass(relu_bypass), .requant_shift(requant_shift),
        .quant_out(q_a), .quant_valid_out(quant_valid_out)
    );
endmodule
