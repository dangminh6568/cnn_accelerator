// Wrapper phang hoa cong mang cho cocotb/Icarus. Mang unpacked khai bao CUNG dai chi so nhu DUT.
// Cong debug dung THAM CHIEU PHAN CAP dut.wr_ptr / dut.mem / dut.kernel_size / dut.num_cin_tiles / dut.rd_addr:
// doi ten thi wrapper khong bien dich (loi to, khong am tham).
module weight_mem_wrap (
    input  logic          clk,
    input  logic          rst_n,
    input  logic          frame_start,
    input  logic [2:0]    cfg_kernel_size,
    input  logic [3:0]    cfg_num_cin_tiles,
    input  logic          valid_in,
    input  logic [511:0]  data_in,
    input  logic          last_in,
    input  logic          rd_en,
    input  logic [2:0]    cout_tile_cnt,
    input  logic [2:0]    ky,
    input  logic [2:0]    kx,
    input  logic [2:0]    cin_tile_cnt,
    output logic          ready_in,
    output logic          load_done,
    output logic          rd_valid,
    output logic [511:0]  rd_weight_flat,
    // debug
    input  logic [10:0]   dbg_idx,
    output logic [511:0]  dbg_word,
    output logic [10:0]   dbg_wr_ptr,
    output logic [2:0]    dbg_kernel,
    output logic [3:0]    dbg_ncin,
    output logic [10:0]   dbg_rd_addr
);
    wire signed [7:0] rw [7:0][7:0];

    weight_mem dut (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .cfg_kernel_size(cfg_kernel_size), .cfg_num_cin_tiles(cfg_num_cin_tiles),
        .valid_in(valid_in), .ready_in(ready_in), .data_in(data_in), .last_in(last_in), .load_done(load_done),
        .rd_en(rd_en), .cout_tile_cnt(cout_tile_cnt), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),
        .rd_valid(rd_valid), .rd_weight(rw)
    );

    genvar gi, gj;
    generate
        for (gi = 0; gi < 8; gi++) begin : li
            for (gj = 0; gj < 8; gj++) begin : lj
                assign rd_weight_flat[(gi*8 + gj)*8 +: 8] = rw[gi][gj];
            end
        end
    endgenerate

    assign dbg_word    = dut.mem[dbg_idx];
    assign dbg_wr_ptr  = dut.wr_ptr;
    assign dbg_kernel  = dut.kernel_size;
    assign dbg_ncin    = dut.num_cin_tiles;
    assign dbg_rd_addr = dut.rd_addr;
endmodule
