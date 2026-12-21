// bias_mem v4.0: MAX_COUT mac dinh 64 -> DEPTH 64, ADDR_W 6, rd_base 6 bit.
module bias_mem #(
    parameter int MAX_COUT  = 64,
    parameter int COUT_TILE = 8,
    parameter int ACC_WIDTH = 32,     // bias INT32

    localparam int DEPTH  = MAX_COUT,
    localparam int ADDR_W = $clog2(DEPTH)
)(
    input  logic clk, rst_n,
    input  logic frame_start,

    input  logic                         valid_in,
    output logic                         ready_in,
    input  logic signed [ACC_WIDTH-1:0]  data_in,
    input  logic                         last_in,
    output logic                         load_done,

    input  logic                       rd_en,
    input  logic [ADDR_W-1:0]          rd_base,

    output logic                              rd_valid,  // tre 1 cycle so voi rd_en
    output logic signed [ACC_WIDTH-1:0]       rd_bias [COUT_TILE-1:0]
);

    logic signed [ACC_WIDTH-1:0] bias_reg [DEPTH-1:0];

    // ---------------- Write side ----------------
    logic [ADDR_W-1:0] wr_ptr;

    assign ready_in = 1'b1;

    always_ff @(posedge clk) begin
        if (valid_in && ready_in)
            bias_reg[wr_ptr] <= data_in;
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            wr_ptr <= '0;
        else if (frame_start)
            wr_ptr <= '0;
        else if (valid_in && ready_in)
            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);
    end

    // ---------------- Read side ----------------
    // bias_reg[rd_base + i], i la hang so luc elaborate -> phep CONG.
    logic                         rd_valid_q;
    logic signed [ACC_WIDTH-1:0]  rd_bias_q [COUT_TILE-1:0];

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rd_valid_q <= 1'b0;
            for (int i = 0; i < COUT_TILE; i++)
                rd_bias_q[i] <= '0;
        end else begin
            rd_valid_q <= rd_en;
            if (rd_en) begin
                for (int i = 0; i < COUT_TILE; i++)
                    rd_bias_q[i] <= bias_reg[rd_base + i];
            end
        end
    end

    assign load_done = valid_in && ready_in && last_in;
    assign rd_valid  = rd_valid_q;
    assign rd_bias   = rd_bias_q;

endmodule
