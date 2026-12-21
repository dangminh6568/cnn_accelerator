// Wrapper flatten cong cho adder_tree (cocotb khong cham duoc port mang unpacked).
//   pe_in[i][j]   o pe_flat[(8i+j)*16 +: 16]
//   tree_out[j]   o tree_flat[20j +: 20]
// Quan sat xuyen vao (tham chieu phan cap, phuc vu REQ-TREE-03 va SVA-T4):
//   stg1_flat[17*(8k+j) +: 17] = stg1_sum[k][j]  (k=0..3);  stg2_flat[18*(8k+j) +: 18] = stg2_sum[k][j] (k=0..1)
module adder_tree_wrap (
    input  logic         clk,
    input  logic         rst_n,
    input  logic         pe_valid_in,
    input  logic [1023:0] pe_flat,
    output logic [159:0]  tree_flat,
    output logic          tree_out_valid,
    output logic [543:0]  stg1_flat,
    output logic [287:0]  stg2_flat,
    output logic          v1,
    output logic          v2
);
    logic signed [15:0] pe_arr [7:0][7:0];
    wire  signed [19:0] t_arr  [7:0];      // phai la wire (Icarus), xem ghi chu o pe_array_wrap

    genvar i, j, k;
    generate
        for (i = 0; i < 8; i++) begin : g_i
            for (j = 0; j < 8; j++) begin : g_j
                assign pe_arr[i][j] = pe_flat[(8*i+j)*16 +: 16];
            end
        end
        for (j = 0; j < 8; j++) begin : g_o
            assign tree_flat[20*j +: 20] = t_arr[j];
            for (k = 0; k < 4; k++) begin : g_s1
                assign stg1_flat[17*(8*k+j) +: 17] = dut.stg1_sum[k][j];
            end
            for (k = 0; k < 2; k++) begin : g_s2
                assign stg2_flat[18*(8*k+j) +: 18] = dut.stg2_sum[k][j];
            end
        end
    endgenerate
    assign v1 = dut.valid_stg1;
    assign v2 = dut.valid_stg2;

    adder_tree #(.CIN_TILE(8), .COUT_TILE(8), .RESULT_WIDTH(16), .ADDER_WIDTH(20)) dut (
        .clk(clk), .rst_n(rst_n), .pe_valid_in(pe_valid_in), .pe_in(pe_arr),
        .tree_out(t_arr), .tree_out_valid(tree_out_valid));
endmodule
