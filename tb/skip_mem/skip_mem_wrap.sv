// Wrapper phang hoa cong mang cho cocotb/Icarus. Cong debug dung THAM CHIEU PHAN CAP dut.wr_ptr / dut.rd_ptr / dut.mem:
// doi ten thi wrapper khong bien dich (loi to, khong am tham).
module skip_mem_wrap (
    input  logic          clk,
    input  logic          rst_n,
    input  logic          frame_start,
    input  logic          valid_in,
    input  logic [63:0]   data_in,
    input  logic          last_in,
    input  logic          rd_en,
    output logic          ready_in,
    output logic          load_done,
    output logic          rd_valid,
    output logic [63:0]   rd_skip_flat,
    // debug
    input  logic [10:0]   dbg_idx,
    output logic [63:0]   dbg_word,
    output logic [10:0]   dbg_wr_ptr,
    output logic [10:0]   dbg_rd_ptr
);
    wire signed [7:0] rs [7:0];

    skip_mem dut (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .valid_in(valid_in), .ready_in(ready_in), .data_in(data_in), .last_in(last_in), .load_done(load_done),
        .rd_en(rd_en), .rd_valid(rd_valid), .rd_skip(rs)
    );

    genvar g;
    generate
        for (g = 0; g < 8; g++) begin : l
            assign rd_skip_flat[g*8 +: 8] = rs[g];
        end
    endgenerate

    assign dbg_word   = dut.mem[dbg_idx];
    assign dbg_wr_ptr = dut.wr_ptr;
    assign dbg_rd_ptr = dut.rd_ptr;
endmodule
