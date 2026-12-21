// Wrapper cho cocotb: line_buffer + control_fsm THAT. sel_fsm = 0: tap lai tu bench (m_*), sel_fsm = 1: tap do control_fsm phat.
// Lam phang data_in (512 bit) va rd_data (8 x INT8 -> 64 bit, lane i o [8i+:8]).
module lbuf_wrap (
    input  logic clk, rst_n, frame_start,
    input  logic [2:0] cfg_kernel_size,
    input  logic [9:0] cfg_in_height, cfg_in_width,
    input  logic [1:0] cfg_stride,
    input  logic [2:0] cfg_pad_top, cfg_pad_left,
    input  logic valid_in,
    input  logic [511:0] data_in_flat,
    output logic ready_in, window_ready,
    input  logic sel_fsm,
    input  logic m_rd_en,
    input  logic [9:0] m_oy, m_ox,
    input  logic [2:0] m_ky, m_kx, m_cin,
    output logic buf_rd_valid,
    output logic [63:0] rd_data_flat,
    // control_fsm
    input  logic [3:0] f_num_cin, f_num_cout,
    input  logic [9:0] f_out_h, f_out_w,
    input  logic f_weight_done, f_bias_done, f_almost_full,
    output logic busy, done,
    // tap hieu dung (nhin thay boi line_buffer)
    output logic e_rd_en,
    output logic [9:0] e_oy, e_ox,
    output logic [2:0] e_ky, e_kx, e_cin
);
    logic t_en; logic [9:0] t_oy, t_ox; logic [2:0] t_ky, t_kx, t_cin, t_cout;
    logic b_en; logic [5:0] b_base; logic fia, lia;
    control_fsm fsm (.clk(clk), .rst_n(rst_n), .frame_start(frame_start), .cfg_kernel_size(cfg_kernel_size),
        .cfg_num_cin_tiles(f_num_cin), .cfg_num_cout_tiles(f_num_cout), .cfg_out_h(f_out_h), .cfg_out_w(f_out_w),
        .cfg_skip_en(1'b0), .busy(busy), .done(done), .weight_load_done(f_weight_done), .bias_load_done(f_bias_done),
        .skip_load_done(1'b0), .tap_rd_en(t_en), .oy(t_oy), .ox(t_ox), .ky(t_ky), .kx(t_kx), .cin_tile_cnt(t_cin),
        .cout_tile_cnt(t_cout), .window_ready(window_ready), .bias_rd_en(b_en), .bias_rd_base(b_base),
        .first_in_acc(fia), .last_in_acc(lia), .ofifo_almost_full(f_almost_full));
    assign e_rd_en = sel_fsm ? t_en  : m_rd_en;
    assign e_oy    = sel_fsm ? t_oy  : m_oy;
    assign e_ox    = sel_fsm ? t_ox  : m_ox;
    assign e_ky    = sel_fsm ? t_ky  : m_ky;
    assign e_kx    = sel_fsm ? t_kx  : m_kx;
    assign e_cin   = sel_fsm ? t_cin : m_cin;
    logic signed [7:0] rd [7:0];
    line_buffer dut (.clk(clk), .rst_n(rst_n), .frame_start(frame_start), .cfg_kernel_size(cfg_kernel_size),
        .cfg_in_height(cfg_in_height), .cfg_in_width(cfg_in_width), .cfg_stride(cfg_stride), .cfg_pad_top(cfg_pad_top),
        .cfg_pad_left(cfg_pad_left), .valid_in(valid_in), .ready_in(ready_in), .data_in(data_in_flat),
        .window_ready(window_ready), .rd_en(e_rd_en), .oy(e_oy), .ox(e_ox), .ky(e_ky), .kx(e_kx), .cin_tile_cnt(e_cin),
        .buf_rd_valid(buf_rd_valid), .rd_data(rd));
    genvar i;
    generate for (i = 0; i < 8; i++) begin : g
        assign rd_data_flat[8*i +: 8] = dut.rd_data[i];   // Icarus 12 khong truyen cong mang khong dong goi ra ngoai: doc truc tiep bien cong
    end endgenerate
endmodule
