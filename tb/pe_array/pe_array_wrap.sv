// Wrapper flatten port cho pe_array (8x8): cocotb khong cham duoc port mang unpacked.
// Dong goi theo Muc 2.4 cua spec (lane 0 o bit thap nhat):
//   act[i]        o act_flat[8i +: 8]
//   weight[i][j]  o weight_flat[(8i+j)*8 +: 8]
//   product[i][j] o product_flat[(8i+j)*16 +: 16]
//   pe_valids[8i+j] = valid_out cua PE[i][j]  (kiem XUYEN VAO: PEA-07 / SVA-A6, tham chieu phan cap
//                                             vao generate block row[i].col[j].u_pe cua pe_array.sv)
module pe_array_wrap (
    input  logic          clk,
    input  logic          rst_n,
    input  logic          valid_in,
    input  logic [63:0]   act_flat,
    input  logic [511:0]  weight_flat,
    output logic [1023:0] product_flat,
    output logic          valid_out,
    output logic [63:0]   pe_valids
);
    logic signed [7:0]  act_arr  [7:0];
    logic signed [7:0]  w_arr    [7:0][7:0];
    // LUU Y: phai la `wire` (net array). Neu khai bao `logic` (bien), Icarus 12 KHONG truyen gia tri
    // qua cong ra dang mang unpacked cua pe_array -> product_flat toan X du PE ben trong tinh dung.
    wire  signed [15:0] p_arr    [7:0][7:0];

    genvar i, j;
    generate
        for (i = 0; i < 8; i++) begin : g_i
            assign act_arr[i] = act_flat[8*i +: 8];
            for (j = 0; j < 8; j++) begin : g_j
                assign w_arr[i][j] = weight_flat[(8*i+j)*8 +: 8];
                assign product_flat[(8*i+j)*16 +: 16] = p_arr[i][j];
                assign pe_valids[8*i+j] = dut.row[i].col[j].u_pe.valid_out;
            end
        end
    endgenerate

    pe_array #(.CIN_TILE(8), .COUT_TILE(8), .DATA_WIDTH(8), .RESULT_WIDTH(16)) dut (
        .clk        (clk),
        .rst_n      (rst_n),
        .valid_in   (valid_in),
        .act_in     (act_arr),
        .weight_in  (w_arr),
        .product_out(p_arr),
        .valid_out  (valid_out)
    );
endmodule
