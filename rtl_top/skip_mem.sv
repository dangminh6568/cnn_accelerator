// skip_mem v4.0 (module moi, Muc 6.12)
// Luu word skip (COUT_TILE x INT8) cua layer; nap truoc khi chay, doc tuan tu
// bang rd_ptr moi lan rd_en (thu tu doc = thu tu group, DR-04).
module skip_mem #(
    parameter int COUT_TILE  = 8,
    parameter int ACT_WIDTH  = 8,
    parameter int SKIP_DEPTH = 2048,

    localparam int WORD_W = COUT_TILE * ACT_WIDTH,   // 64
    localparam int DEPTH  = SKIP_DEPTH,
    localparam int ADDR_W = $clog2(DEPTH)            // 11
)(
    input  logic clk, rst_n,
    input  logic frame_start,

    // load interface
    input  logic                valid_in,
    output logic                ready_in,
    input  logic [WORD_W-1:0]   data_in,
    input  logic                last_in,
    output logic                load_done,

    // read interface (rd_en = bias_rd_en AND cfg_skip_en, ghep o top)
    input  logic                        rd_en,
    output logic                        rd_valid,   // tre 1 cycle so voi rd_en
    output logic signed [ACT_WIDTH-1:0] rd_skip [COUT_TILE-1:0]
);

    logic [WORD_W-1:0] mem [DEPTH-1:0];   // khong reset (Muc 0.5)
    logic [ADDR_W-1:0] wr_ptr;
    logic [ADDR_W-1:0] rd_ptr;

    assign ready_in = 1'b1;

    // ---------------- Write side ----------------
    always_ff @(posedge clk) begin
        if (valid_in && ready_in)
            mem[wr_ptr] <= data_in;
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
    logic [WORD_W-1:0] rd_data_q;
    logic              rd_valid_q;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rd_valid_q <= 1'b0;
            rd_data_q  <= '0;
            rd_ptr     <= '0;
        end else begin
            rd_valid_q <= rd_en;
            if (rd_en)
                rd_data_q <= mem[rd_ptr];

            if (frame_start)
                rd_ptr <= '0;
            else if (rd_en)
                rd_ptr <= rd_ptr + 1'b1;
        end
    end

    assign load_done = valid_in && ready_in && last_in;
    assign rd_valid  = rd_valid_q;

    // Unpack: lane j o bit [j*ACT_WIDTH +: ACT_WIDTH]
    genvar gj;
    generate
        for (gj = 0; gj < COUT_TILE; gj++) begin : g_lane
            assign rd_skip[gj] = rd_data_q[gj*ACT_WIDTH +: ACT_WIDTH];
        end
    endgenerate

endmodule
