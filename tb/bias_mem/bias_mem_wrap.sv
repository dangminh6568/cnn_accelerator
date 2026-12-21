// Wrapper phang hoa cong mang cho cocotb/Icarus.
// Mang unpacked khai bao CUNG dai chi so [7:0] nhu DUT (Verilator noi theo vi tri, Icarus theo chi so).
// Cong debug doc tham chieu phan cap dut.wr_ptr va dut.bias_reg: doi ten thi wrapper khong bien dich.
module bias_mem_wrap (
    input  logic          clk,
    input  logic          rst_n,
    input  logic          frame_start,
    input  logic          valid_in,
    input  logic [31:0]   data_in,
    input  logic          last_in,
    input  logic          rd_en,
    input  logic [5:0]    rd_base,
    output logic          ready_in,
    output logic          load_done,
    output logic          rd_valid,
    output logic [255:0]  rd_bias_flat,
    output logic [5:0]    dbg_wr_ptr,
    output logic [2047:0] dbg_mem_flat
);
    wire signed [31:0] rb [7:0];

    bias_mem dut (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .valid_in(valid_in), .ready_in(ready_in), .data_in(data_in), .last_in(last_in),
        .load_done(load_done), .rd_en(rd_en), .rd_base(rd_base),
        .rd_valid(rd_valid), .rd_bias(rb)
    );

    genvar g;
    generate
        for (g = 0; g < 8; g++) begin : l
            assign rd_bias_flat[g*32 +: 32] = rb[g];
        end
        for (g = 0; g < 64; g++) begin : m
            assign dbg_mem_flat[g*32 +: 32] = dut.bias_reg[g];
        end
    endgenerate

    assign dbg_wr_ptr = dut.wr_ptr;
endmodule
