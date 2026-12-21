// conv_accel_top v4.0: noi day theo CONVX Spec v4.0 Muc 7.2 (#1 - #41).
// Chua duoc bien dich / mo phong.
module conv_accel_top #(
    parameter int CIN_TILE         = 8,
    parameter int COUT_TILE        = 8,
    parameter int K_MAX            = 5,
    parameter int ACT_WIDTH        = 8,
    parameter int RESULT_WIDTH     = 16,
    parameter int ADDER_WIDTH      = 20,
    parameter int ACC_WIDTH        = 32,
    parameter int QUANT_OUT        = 8,
    parameter int MAX_CIN          = 64,
    parameter int MAX_COUT         = 64,
    parameter int MAX_DIM          = 256,
    parameter int OFIFO_DEPTH      = 16,
    parameter int SKIP_DEPTH       = 2048,
    parameter int PIPE_DELAY_TREE  = 5,
    parameter int PIPE_DELAY_TOTAL = 9,

    localparam int DIM_W    = $clog2(MAX_DIM) + 2,
    localparam int BADDR_W  = $clog2(MAX_COUT),
    localparam int PIXEL_W  = MAX_CIN * ACT_WIDTH,                 // 512
    localparam int WORD_W   = CIN_TILE * COUT_TILE * ACT_WIDTH,    // 512 (weight)
    localparam int SKIP_W   = COUT_TILE * ACT_WIDTH,               // 64
    localparam int OUT_W    = COUT_TILE * QUANT_OUT                // 64
)(
    input  logic clk,
    input  logic rst_n,

    // APB-lite
    input  logic [7:0]  cfg_addr,
    input  logic [31:0] cfg_wdata,
    input  logic        cfg_wen,
    input  logic        cfg_ren,
    output logic [31:0] cfg_rdata,

    // luong weight
    input  logic                wload_valid,
    input  logic [WORD_W-1:0]   wload_data,
    input  logic                wload_last,
    output logic                wload_ready,

    // luong bias
    input  logic                         bload_valid,
    input  logic signed [ACC_WIDTH-1:0]  bload_data,
    input  logic                         bload_last,
    output logic                         bload_ready,

    // luong skip
    input  logic                skip_valid,
    input  logic [SKIP_W-1:0]   skip_data,
    input  logic                skip_last,
    output logic                skip_ready,

    // luong pixel
    input  logic                in_valid,
    input  logic [PIXEL_W-1:0]  in_data,
    output logic                in_ready,

    // luong output
    input  logic                out_ready,
    output logic                out_valid,
    output logic [OUT_W-1:0]    out_data,

    output logic busy,
    output logic done,
    output logic error
);

    // ---------------- cfg_reg_block ----------------
    logic                frame_start, soft_reset, cfg_error;
    logic [2:0]          cfg_kernel_size;
    logic [1:0]          cfg_stride;
    logic                cfg_pad_mode;
    logic [7:0]          cfg_in_channels, cfg_out_channels;
    logic [DIM_W-1:0]    cfg_in_height, cfg_in_width;
    logic [4:0]          cfg_requant_shift;
    logic                cfg_relu_bypass, cfg_skip_en;
    logic [4:0]          cfg_skip_shift;
    logic [3:0]          cfg_num_cin_tiles, cfg_num_cout_tiles;
    logic [DIM_W-1:0]    cfg_out_h, cfg_out_w;
    logic [2:0]          cfg_pad_top, cfg_pad_left;

    // ---------------- control_fsm ----------------
    logic                fsm_busy, fsm_done;
    logic                tap_rd_en;
    logic [DIM_W-1:0]    oy, ox;
    logic [2:0]          ky, kx, cin_tile_cnt, cout_tile_cnt;
    logic                bias_rd_en;
    logic [BADDR_W-1:0]  bias_rd_base;
    logic                first_in_acc, last_in_acc;

    // ---------------- bo nho ----------------
    logic                weight_load_done, bias_load_done, skip_load_done;
    logic                w_rd_valid, b_rd_valid, s_rd_valid;
    logic                window_ready, buf_rd_valid;
    logic signed [ACT_WIDTH-1:0]  rd_weight [CIN_TILE-1:0][COUT_TILE-1:0];
    logic signed [ACT_WIDTH-1:0]  rd_data   [CIN_TILE-1:0];
    logic signed [ACC_WIDTH-1:0]  rd_bias   [COUT_TILE-1:0];
    logic signed [ACT_WIDTH-1:0]  rd_skip   [COUT_TILE-1:0];

    // ---------------- datapath ----------------
    logic                         pea_valid_in, pea_valid_out;
    logic signed [RESULT_WIDTH-1:0] product_out [CIN_TILE-1:0][COUT_TILE-1:0];
    logic signed [ADDER_WIDTH-1:0]  tree_out [COUT_TILE-1:0];
    logic                         tree_out_valid;
    logic signed [ACC_WIDTH-1:0]  acc_out [COUT_TILE-1:0];
    logic                         acc_out_valid;
    logic signed [QUANT_OUT-1:0]  quant_out [COUT_TILE-1:0];
    logic                         quant_valid_out;

    // ---------------- output_fifo ----------------
    logic                ofifo_almost_full, ofifo_overflow, ofifo_empty;

    // #2, #3, #4: trang thai ra port
    assign busy  = fsm_busy;
    assign done  = fsm_done;
    assign error = cfg_error;

    // #1
    cfg_reg_block #(
        .MAX_CIN(MAX_CIN), .MAX_COUT(MAX_COUT),
        .CIN_TILE(CIN_TILE), .COUT_TILE(COUT_TILE), .MAX_DIM(MAX_DIM)
    ) u_cfg (
        .clk(clk), .rst_n(rst_n),
        .addr(cfg_addr), .wdata(cfg_wdata), .wen(cfg_wen),
        .rdata(cfg_rdata), .ren(cfg_ren),
        .frame_start(frame_start), .soft_reset(soft_reset),
        .busy_in(fsm_busy), .done_in(fsm_done),
        .cfg_error(cfg_error),
        .cfg_kernel_size(cfg_kernel_size), .cfg_stride(cfg_stride),
        .cfg_pad_mode(cfg_pad_mode),
        .cfg_in_channels(cfg_in_channels), .cfg_out_channels(cfg_out_channels),
        .cfg_in_height(cfg_in_height), .cfg_in_width(cfg_in_width),
        .cfg_requant_shift(cfg_requant_shift),
        .cfg_relu_bypass(cfg_relu_bypass), .cfg_skip_en(cfg_skip_en),
        .cfg_skip_shift(cfg_skip_shift),
        .cfg_num_cin_tiles(cfg_num_cin_tiles), .cfg_num_cout_tiles(cfg_num_cout_tiles),
        .cfg_out_h(cfg_out_h), .cfg_out_w(cfg_out_w),
        .cfg_pad_top(cfg_pad_top), .cfg_pad_left(cfg_pad_left)
    );

    // #5, #7, #8, #9, #13, #15, #17 - #21, #27, #28, #33, #36, #37
    control_fsm #(
        .MAX_CIN(MAX_CIN), .MAX_COUT(MAX_COUT),
        .CIN_TILE(CIN_TILE), .COUT_TILE(COUT_TILE),
        .K_MAX(K_MAX), .MAX_DIM(MAX_DIM),
        .PIPE_DELAY_TREE(PIPE_DELAY_TREE), .PIPE_DELAY_TOTAL(PIPE_DELAY_TOTAL)
    ) u_fsm (
        .clk(clk), .rst_n(rst_n),
        .frame_start(frame_start),
        .cfg_kernel_size(cfg_kernel_size),
        .cfg_num_cin_tiles(cfg_num_cin_tiles),
        .cfg_num_cout_tiles(cfg_num_cout_tiles),
        .cfg_out_h(cfg_out_h), .cfg_out_w(cfg_out_w),
        .cfg_skip_en(cfg_skip_en),
        .busy(fsm_busy), .done(fsm_done),
        .weight_load_done(weight_load_done),
        .bias_load_done(bias_load_done),
        .skip_load_done(skip_load_done),
        .tap_rd_en(tap_rd_en),
        .oy(oy), .ox(ox), .ky(ky), .kx(kx),
        .cin_tile_cnt(cin_tile_cnt), .cout_tile_cnt(cout_tile_cnt),
        .window_ready(window_ready),
        .bias_rd_en(bias_rd_en), .bias_rd_base(bias_rd_base),
        .first_in_acc(first_in_acc), .last_in_acc(last_in_acc),
        .ofifo_almost_full(ofifo_almost_full)
    );

    // #12, #13
    weight_mem #(
        .K_MAX(K_MAX), .MAX_CIN(MAX_CIN), .MAX_COUT(MAX_COUT),
        .CIN_TILE(CIN_TILE), .COUT_TILE(COUT_TILE), .ACT_WIDTH(ACT_WIDTH)
    ) u_wmem (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .cfg_kernel_size(cfg_kernel_size), .cfg_num_cin_tiles(cfg_num_cin_tiles),
        .valid_in(wload_valid), .ready_in(wload_ready),
        .data_in(wload_data), .last_in(wload_last),
        .load_done(weight_load_done),
        .rd_en(tap_rd_en),
        .cout_tile_cnt(cout_tile_cnt), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),
        .rd_valid(w_rd_valid), .rd_weight(rd_weight)
    );

    // #14, #15, #28
    bias_mem #(
        .MAX_COUT(MAX_COUT), .COUT_TILE(COUT_TILE), .ACC_WIDTH(ACC_WIDTH)
    ) u_bmem (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .valid_in(bload_valid), .ready_in(bload_ready),
        .data_in(bload_data), .last_in(bload_last),
        .load_done(bias_load_done),
        .rd_en(bias_rd_en), .rd_base(bias_rd_base),
        .rd_valid(b_rd_valid), .rd_bias(rd_bias)
    );

    // #35, #36, #38, #41. rd_en chi bat khi skip_en = 1 (#38)
    skip_mem #(
        .COUT_TILE(COUT_TILE), .ACT_WIDTH(ACT_WIDTH), .SKIP_DEPTH(SKIP_DEPTH)
    ) u_smem (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .valid_in(skip_valid), .ready_in(skip_ready),
        .data_in(skip_data), .last_in(skip_last),
        .load_done(skip_load_done),
        .rd_en(bias_rd_en & cfg_skip_en),
        .rd_valid(s_rd_valid), .rd_skip(rd_skip)
    );

    // #16
    line_buffer #(
        .K_MAX(K_MAX), .MAX_DIM(MAX_DIM), .MAX_CIN(MAX_CIN),
        .CIN_TILE(CIN_TILE), .ACT_WIDTH(ACT_WIDTH)
    ) u_lbuf (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .cfg_kernel_size(cfg_kernel_size),
        .cfg_in_height(cfg_in_height), .cfg_in_width(cfg_in_width),
        .cfg_stride(cfg_stride),
        .cfg_pad_top(cfg_pad_top), .cfg_pad_left(cfg_pad_left),
        .valid_in(in_valid), .ready_in(in_ready), .data_in(in_data),
        .window_ready(window_ready),
        .rd_en(tap_rd_en),
        .oy(oy), .ox(ox), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),
        .buf_rd_valid(buf_rd_valid), .rd_data(rd_data)
    );

    // #22, #23, #24: valid chi khi ca hai du lieu san sang
    assign pea_valid_in = buf_rd_valid & w_rd_valid;

    pe_array #(
        .CIN_TILE(CIN_TILE), .COUT_TILE(COUT_TILE),
        .DATA_WIDTH(ACT_WIDTH), .RESULT_WIDTH(RESULT_WIDTH)
    ) u_pea (
        .clk(clk), .rst_n(rst_n),
        .valid_in(pea_valid_in),
        .act_in(rd_data), .weight_in(rd_weight),
        .product_out(product_out), .valid_out(pea_valid_out)
    );

    // #25
    adder_tree #(
        .CIN_TILE(CIN_TILE), .COUT_TILE(COUT_TILE),
        .RESULT_WIDTH(RESULT_WIDTH), .ADDER_WIDTH(ADDER_WIDTH)
    ) u_tree (
        .clk(clk), .rst_n(rst_n),
        .pe_valid_in(pea_valid_out), .pe_in(product_out),
        .tree_out(tree_out), .tree_out_valid(tree_out_valid)
    );

    // #26, #27
    accumulator_bank #(
        .COUT_TILE(COUT_TILE), .ADDER_WIDTH(ADDER_WIDTH), .ACC_WIDTH(ACC_WIDTH)
    ) u_acc (
        .clk(clk), .rst_n(rst_n),
        .tree_valid_in(tree_out_valid), .tree_in(tree_out),
        .first_in(first_in_acc), .last_in(last_in_acc),
        .acc_out(acc_out), .acc_out_valid(acc_out_valid)
    );

    // #11, #29, #30, #39, #40. acc_valid_in CHI lay tu acc_out_valid.
    // rd_bias va rd_skip noi thang, khong qua control_fsm.
    post_processing #(
        .COUT_TILE(COUT_TILE), .ACC_WIDTH(ACC_WIDTH),
        .SKIP_WIDTH(ACT_WIDTH), .QUANT_OUT(QUANT_OUT)
    ) u_post (
        .clk(clk), .rst_n(rst_n),
        .acc_valid_in(acc_out_valid),
        .acc_in(acc_out), .bias_in(rd_bias), .skip_in(rd_skip),
        .skip_en(cfg_skip_en), .skip_shift(cfg_skip_shift),
        .relu_bypass(cfg_relu_bypass),
        .requant_shift(cfg_requant_shift),
        .quant_out(quant_out), .quant_valid_out(quant_valid_out)
    );

    // #6, #31, #32, #33, #34. soft_reset noi THANG tu cfg_reg_block.
    output_fifo #(
        .QUANT_OUT(QUANT_OUT), .COUT_TILE(COUT_TILE),
        .OFIFO_DEPTH(OFIFO_DEPTH), .PIPE_DELAY_TOTAL(PIPE_DELAY_TOTAL)
    ) u_ofifo (
        .clk(clk), .rst_n(rst_n),
        .valid_in(quant_valid_out), .data_in(quant_out),
        .valid_out(out_valid), .ready_out(out_ready), .data_out(out_data),
        .ofifo_almost_full(ofifo_almost_full),
        .soft_reset(soft_reset),
        .ofifo_overflow(ofifo_overflow), .ofifo_empty(ofifo_empty)
    );

`ifdef CONVX_ASSERT
    // #30, #39: rd_valid cua bias_mem / skip_mem phai trung acc_out_valid
    always @(posedge clk) begin
        if (rst_n) begin
            if (b_rd_valid !== acc_out_valid)
                $error("bias_mem.rd_valid != acc_out_valid");
            if (cfg_skip_en && (s_rd_valid !== acc_out_valid))
                $error("skip_mem.rd_valid != acc_out_valid");
            if (ofifo_overflow)
                $error("output_fifo overflow");
        end
    end
`endif

endmodule
