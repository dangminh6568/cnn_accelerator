// Wrapper flatten cho accumulator_bank (cocotb khong cham duoc port mang unpacked).
//   tree_in[j] o tree_flat[20j +: 20];  acc_out[j] o acc_flat[32j +: 32]
// Quan sat xuyen vao: accreg_flat[32j +: 32] = acc_reg[j]  (REQ-ACC-01/04: acc_reg la trang thai duoc spec mo ta)
module accumulator_bank_wrap (
    input  logic         clk,
    input  logic         rst_n,
    input  logic         tree_valid_in,
    input  logic [159:0] tree_flat,
    input  logic         first_in,
    input  logic         last_in,
    output logic [255:0] acc_flat,
    output logic         acc_out_valid,
    output logic [255:0] accreg_flat
);
    logic signed [19:0] t_arr [7:0];
    wire  signed [31:0] a_arr [7:0];       // phai la wire (Icarus), xem ghi chu o pe_array_wrap
    genvar j;
    generate
        for (j = 0; j < 8; j++) begin : g
            assign t_arr[j] = tree_flat[20*j +: 20];
            assign acc_flat[32*j +: 32] = a_arr[j];
            assign accreg_flat[32*j +: 32] = dut.acc_reg[j];
        end
    endgenerate
    accumulator_bank #(.COUT_TILE(8), .ADDER_WIDTH(20), .ACC_WIDTH(32)) dut (
        .clk(clk), .rst_n(rst_n), .tree_valid_in(tree_valid_in), .tree_in(t_arr),
        .first_in(first_in), .last_in(last_in), .acc_out(a_arr), .acc_out_valid(acc_out_valid));
endmodule
