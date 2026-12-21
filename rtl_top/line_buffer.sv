// line_buffer v4.0: MAX_CIN mac dinh 64 -> pixel 512 bit; cin_tile_cnt 3 bit.
// Logic giu nguyen v3.0 (OI-02 chua sua).
module line_buffer #(
    parameter int K_MAX     = 5,
    parameter int MAX_DIM   = 256,
    parameter int MAX_CIN   = 64,
    parameter int CIN_TILE  = 8,
    parameter int ACT_WIDTH = 8,
    localparam int PIXEL_W = MAX_CIN * ACT_WIDTH,          // 512
    localparam int DIM_W   = $clog2(MAX_DIM) + 2,          // 10 bit

    localparam int ROW_DEPTH  = K_MAX * MAX_DIM,
    localparam int ROW_ADDR_W = $clog2(ROW_DEPTH)
)(
    input  logic clk, rst_n,
    input  logic frame_start,

    input  logic [2:0]                  cfg_kernel_size,
    input  logic [DIM_W-1:0]            cfg_in_height, cfg_in_width,
    input  logic [1:0]                  cfg_stride,
    input  logic [2:0]                  cfg_pad_top, cfg_pad_left,

    input  logic                        valid_in,
    output logic                        ready_in,
    input  logic signed [PIXEL_W-1:0]   data_in,

    output logic                        window_ready,

    input  logic                        rd_en,
    input  logic [DIM_W-1:0]            oy, ox,
    input  logic [2:0]                  ky, kx,
    input  logic [2:0]                  cin_tile_cnt,

    output logic                        buf_rd_valid, // tre 1 cycle so voi rd_en
    output logic signed [ACT_WIDTH-1:0] rd_data [CIN_TILE-1:0]
);

// thanh ghi cau hinh
logic [2:0]       kernel_size;
logic [DIM_W-1:0] in_height, in_width;
logic [1:0]       stride;
logic [2:0]       pad_top, pad_left;

// bo dem theo doi nap
logic [DIM_W-1:0]        wr_x, wr_y;
logic signed [DIM_W-1:0] written_row;   // so hang da ghi xong, offset = +pad_top

// max_row_needed: THANH GHI (cat critical path khoi oy)
logic signed [DIM_W:0] max_row_needed;

// Mang buffer 1 chieu
logic signed [PIXEL_W-1:0] row_buf [0:ROW_DEPTH-1];

// Ham dia chi gop, dung chung cho ghi va doc.
// Gia dinh MAX_DIM la luy thua 2 (OI-10).
function automatic logic [ROW_ADDR_W-1:0] row_addr(
    input logic [DIM_W-1:0] r,
    input logic [DIM_W-1:0] c
);
    row_addr = (ROW_ADDR_W'(r) << $clog2(MAX_DIM)) + ROW_ADDR_W'(c);
endfunction

// duong doc (to hop)
logic signed [DIM_W:0]    row_idx;
logic signed [DIM_W:0]    col_idx;
logic                     is_pad;
logic [$clog2(K_MAX)-1:0] phys_row;

always_comb begin
    row_idx  = $signed({1'b0, oy}) * stride + ky - $signed({1'b0, pad_top});
    col_idx  = $signed({1'b0, ox}) * stride + kx - $signed({1'b0, pad_left});
    is_pad   = (row_idx < 0) || (row_idx >= in_height) || (col_idx < 0) || (col_idx >= in_width);
    phys_row = row_idx % K_MAX;
end

// stride in {1,2} -> mux/shift
logic [DIM_W-1:0] oy_scaled;
assign oy_scaled = (stride == 2'd2) ? {oy[DIM_W-2:0], 1'b0} : oy;

// cap nhat max_row_needed moi cycle, sau 1 tang flop
always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        max_row_needed <= '0;
    end else begin
        if ($signed({1'b0, oy_scaled}) + (kernel_size - 1) - $signed({1'b0, pad_top})
            > $signed({1'b0, in_height}) - 1)
            max_row_needed <= $signed({1'b0, in_height}) + $signed({1'b0, pad_top});
        else
            max_row_needed <= $signed({1'b0, oy_scaled}) + kernel_size;
    end
end

always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        kernel_size  <= '0;
        in_height    <= '0;
        in_width     <= '0;
        stride       <= '0;
        pad_top      <= '0;
        pad_left     <= '0;
        wr_x         <= '0;
        wr_y         <= '0;
        written_row  <= '0;
        buf_rd_valid <= '0;

    end else begin

        if (frame_start) begin
            kernel_size <= cfg_kernel_size;
            in_height   <= cfg_in_height;
            in_width    <= cfg_in_width;
            stride      <= cfg_stride;
            pad_top     <= cfg_pad_top;
            pad_left    <= cfg_pad_left;
            wr_x        <= '0;
            wr_y        <= '0;
            written_row <= cfg_pad_top;

        end else if (valid_in && ready_in) begin

            row_buf[row_addr(wr_y, wr_x)] <= data_in;

            if (wr_x < in_width - 1) begin
                wr_x <= wr_x + 1;
            end else begin
                wr_x <= 0;
                if (wr_y < K_MAX - 1) begin
                    wr_y <= wr_y + 1;
                end else begin
                    wr_y <= 0;
                end
                written_row <= written_row + 1;
            end
        end

        buf_rd_valid <= rd_en;

        if (rd_en) begin
            if (is_pad) begin
                for (int i = 0; i < CIN_TILE; i++) begin
                    rd_data[i] <= '0;
                end
            end else begin
                logic [CIN_TILE*ACT_WIDTH-1:0] cin_slice;
                cin_slice = row_buf[row_addr({{(DIM_W-$clog2(K_MAX)){1'b0}}, phys_row}, col_idx[DIM_W-1:0])]
                                [(cin_tile_cnt*CIN_TILE)*ACT_WIDTH +: CIN_TILE*ACT_WIDTH];
                for (int i = 0; i < CIN_TILE; i++) begin
                    rd_data[i] <= cin_slice[i*ACT_WIDTH +: ACT_WIDTH];
                end
            end
        end
    end
end

assign window_ready = (written_row >= max_row_needed);
assign ready_in     = !window_ready;

endmodule
