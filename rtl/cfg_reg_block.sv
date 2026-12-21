// cfg_reg_block v4.0
// Them thanh ghi POST_CFG (0x18): relu_bypass, skip_en, skip_shift.
// MAX_CIN/MAX_COUT = 64; cfg_num_*_tiles 4 bit; them loi skip_shift > 23.
module cfg_reg_block #(
    parameter int MAX_CIN   = 64,
    parameter int MAX_COUT  = 64,
    parameter int CIN_TILE  = 8,
    parameter int COUT_TILE = 8,
    parameter int MAX_DIM   = 256,

    localparam int DIM_W = $clog2(MAX_DIM) + 2
)(
    input  logic clk,
    input  logic rst_n,

    // bus APB-lite
    input  logic [7:0]  addr,
    input  logic [31:0] wdata,
    input  logic        wen,
    output logic [31:0] rdata,
    input  logic        ren,

    // tin hieu cho control_fsm va cac bo nho
    output logic frame_start,     // xung bat dau layer
    output logic soft_reset,      // xung xoa output_fifo (chi khi busy=0)

    // Trang thai tu control_fsm
    input  logic busy_in,
    input  logic done_in,

    // Kiem tra cau hinh
    output logic cfg_error,

    // Truong cau hinh tho
    output logic [2:0]       cfg_kernel_size,
    output logic [1:0]       cfg_stride,
    output logic             cfg_pad_mode,        // 0=VALID, 1=SAME
    output logic [7:0]       cfg_in_channels,
    output logic [7:0]       cfg_out_channels,
    output logic [DIM_W-1:0] cfg_in_height,
    output logic [DIM_W-1:0] cfg_in_width,
    output logic [4:0]       cfg_requant_shift,
    output logic             cfg_relu_bypass,     // 1 = bo qua ReLU
    output logic             cfg_skip_en,         // 1 = layer co cong skip
    output logic [4:0]       cfg_skip_shift,      // hop le 0..23

    // Gia tri dan xuat
    output logic [3:0]       cfg_num_cin_tiles,   // = ceil(in_channels/CIN_TILE), toi da 8
    output logic [3:0]       cfg_num_cout_tiles,  // = ceil(out_channels/COUT_TILE), toi da 8
    output logic [DIM_W-1:0] cfg_out_h,
    output logic [DIM_W-1:0] cfg_out_w,
    output logic [2:0]       cfg_pad_top,
    output logic [2:0]       cfg_pad_left
);

    // dia chi thanh ghi
    localparam logic [7:0] CTRL        = 8'h00;
    localparam logic [7:0] STATUS      = 8'h04;
    localparam logic [7:0] LAYER_CFG0  = 8'h08;
    localparam logic [7:0] LAYER_CFG1  = 8'h0c;
    localparam logic [7:0] LAYER_CFG2  = 8'h10;
    localparam logic [7:0] REQUANT_CFG = 8'h14;
    localparam logic [7:0] POST_CFG    = 8'h18;

    // truong bit
    logic [2:0]       kernel_size;
    logic [1:0]       stride;
    logic             pad_mode;
    logic [7:0]       in_channels;
    logic [7:0]       out_channels;
    logic [DIM_W-1:0] in_height;
    logic [DIM_W-1:0] in_width;
    logic [4:0]       requant_shift;
    logic             relu_bypass;
    logic             skip_en;
    logic [4:0]       skip_shift;

    logic done;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            kernel_size   <= '0;
            stride        <= '0;
            pad_mode      <= '0;
            in_channels   <= '0;
            out_channels  <= '0;
            in_height     <= '0;
            in_width      <= '0;
            requant_shift <= '0;
            relu_bypass   <= '0;
            skip_en       <= '0;
            skip_shift    <= '0;
        end else if (wen) begin
            unique case (addr)
                LAYER_CFG0: begin
                    kernel_size <= wdata[2:0];
                    stride      <= wdata[4:3];
                    pad_mode    <= wdata[5];
                end
                LAYER_CFG1: begin
                    in_channels  <= wdata[7:0];
                    out_channels <= wdata[15:8];
                end
                LAYER_CFG2: begin
                    in_height <= wdata[DIM_W-1:0];
                    in_width  <= wdata[10+DIM_W-1:10];
                end
                REQUANT_CFG: begin
                    requant_shift <= wdata[4:0];
                end
                POST_CFG: begin
                    relu_bypass <= wdata[0];
                    skip_en     <= wdata[1];
                    skip_shift  <= wdata[6:2];
                end
                default: ;
            endcase
        end
    end

    assign cfg_error =
        !(kernel_size == 3'd1 || kernel_size == 3'd3 || kernel_size == 3'd5) ||
        !(stride == 2'd1 || stride == 2'd2) ||
        (in_channels  == 8'd0) || (in_channels  > MAX_CIN[7:0])  ||
        (out_channels == 8'd0) || (out_channels > MAX_COUT[7:0]) ||
        (in_height == '0) || (in_height > MAX_DIM) ||
        (in_width  == '0) || (in_width  > MAX_DIM) ||
        (skip_en && (skip_shift > 5'd23));

    // START / SOFT_RESET: ghi-1-de-sinh-xung, khong co thanh ghi luu
    assign frame_start = wen && (addr == CTRL) && wdata[0] && !cfg_error;
    assign soft_reset  = wen && (addr == CTRL) && wdata[1] && !busy_in;

    // DONE: giu cho den START ke tiep
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            done <= 1'b0;
        else if (frame_start)
            done <= 1'b0;
        else if (done_in)
            done <= 1'b1;
    end

    // truong tho (to hop)
    assign cfg_kernel_size   = kernel_size;
    assign cfg_stride        = stride;
    assign cfg_pad_mode      = pad_mode;
    assign cfg_in_channels   = in_channels;
    assign cfg_out_channels  = out_channels;
    assign cfg_in_height     = in_height;
    assign cfg_in_width      = in_width;
    assign cfg_requant_shift = requant_shift;
    assign cfg_relu_bypass   = relu_bypass;
    assign cfg_skip_en       = skip_en;
    assign cfg_skip_shift    = skip_shift;

    // Gia tri dan xuat
    logic [DIM_W-1:0] out_h_valid, out_w_valid;
    logic [DIM_W-1:0] out_h_same,  out_w_same;
    logic [DIM_W:0]   out_h_m1_scaled, out_w_m1_scaled; // (out-1)*stride
    logic [DIM_W:0]   pad_total_h, pad_total_w;

    always_comb begin
        // VALID: out = floor((in - k)/stride) + 1
        if (stride == 2'd2) begin
            out_h_valid = ((in_height - kernel_size) >> 1) + 1'b1;
            out_w_valid = ((in_width  - kernel_size) >> 1) + 1'b1;
        end else begin
            out_h_valid = (in_height - kernel_size) + 1'b1;
            out_w_valid = (in_width  - kernel_size) + 1'b1;
        end

        // SAME: out = ceil(in/stride)
        if (stride == 2'd2) begin
            out_h_same = (in_height + 1'b1) >> 1;
            out_w_same = (in_width  + 1'b1) >> 1;
        end else begin
            out_h_same = in_height;
            out_w_same = in_width;
        end

        cfg_out_h = pad_mode ? out_h_same : out_h_valid;
        cfg_out_w = pad_mode ? out_w_same : out_w_valid;

        // pad_total = max((out-1)*stride + k - in, 0), chi cho SAME
        out_h_m1_scaled = (stride == 2'd2) ? ({1'b0, cfg_out_h} - 1'b1) << 1
                                            : ({1'b0, cfg_out_h} - 1'b1);
        out_w_m1_scaled = (stride == 2'd2) ? ({1'b0, cfg_out_w} - 1'b1) << 1
                                            : ({1'b0, cfg_out_w} - 1'b1);

        pad_total_h = (out_h_m1_scaled + kernel_size > in_height)
                        ? (out_h_m1_scaled + kernel_size - in_height) : '0;
        pad_total_w = (out_w_m1_scaled + kernel_size > in_width)
                        ? (out_w_m1_scaled + kernel_size - in_width) : '0;

        cfg_pad_top  = pad_mode ? (pad_total_h >> 1) : 3'd0;
        cfg_pad_left = pad_mode ? (pad_total_w >> 1) : 3'd0;
    end

    // so tile: toi da 8 -> 4 bit
    assign cfg_num_cin_tiles  = 4'((in_channels  + (CIN_TILE[7:0]  - 1)) / CIN_TILE[7:0]);
    assign cfg_num_cout_tiles = 4'((out_channels + (COUT_TILE[7:0] - 1)) / COUT_TILE[7:0]);

    // doc thanh ghi
    always_comb begin
        rdata = 32'd0;
        if (ren) begin
            unique case (addr)
                CTRL:        rdata = '0;
                STATUS:      rdata = {29'd0, cfg_error, done, busy_in};
                LAYER_CFG0:  rdata = {26'd0, pad_mode, stride, kernel_size};
                LAYER_CFG1:  rdata = {16'd0, out_channels, in_channels};
                LAYER_CFG2:  rdata = {{(32-10-DIM_W){1'b0}}, in_width, in_height};
                REQUANT_CFG: rdata = {27'd0, requant_shift};
                POST_CFG:    rdata = {25'd0, skip_shift, skip_en, relu_bypass};
                default:     rdata = 32'd0;
            endcase
        end
    end

endmodule
