// weight_mem v4.0: MAX_CIN/MAX_COUT mac dinh 64 -> DEPTH 1600, ADDR_W 11.
// cfg_num_cin_tiles 4 bit; cout_tile_cnt / cin_tile_cnt 3 bit.
module weight_mem #(
    parameter int K_MAX     = 5,
    parameter int MAX_CIN   = 64,
    parameter int MAX_COUT  = 64,
    parameter int CIN_TILE  = 8,
    parameter int COUT_TILE = 8,
    parameter int ACT_WIDTH = 8,

    localparam int WORD_W = CIN_TILE * COUT_TILE * ACT_WIDTH,                          // 512
    localparam int DEPTH  = (MAX_COUT/COUT_TILE) * K_MAX * K_MAX * (MAX_CIN/CIN_TILE), // 1600
    localparam int ADDR_W = $clog2(DEPTH)                                              // 11
)(
    input  logic clk, rst_n,
    input  logic frame_start,

    input  logic [2:0] cfg_kernel_size,
    input  logic [3:0] cfg_num_cin_tiles,   // toi da 8 -> 4 bit

    // load interface
    input  logic                valid_in,
    output logic                ready_in,
    input  logic [WORD_W-1:0]   data_in,
    input  logic                last_in,
    output logic                load_done,
    // read interface
    input  logic                rd_en,
    input  logic [2:0]          cout_tile_cnt,
    input  logic [2:0]          ky, kx,
    input  logic [2:0]          cin_tile_cnt,

    output logic                        rd_valid,   // tre 1 cycle so voi rd_en
    output logic signed [ACT_WIDTH-1:0] rd_weight [CIN_TILE-1:0][COUT_TILE-1:0]
);

    logic [WORD_W-1:0] mem [DEPTH-1:0];
    logic [ADDR_W-1:0] wr_ptr;

    assign ready_in = 1'b1;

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

    // cau hinh da chot o frame_start
    logic [2:0] kernel_size;
    logic [3:0] num_cin_tiles;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            kernel_size   <= '0;
            num_cin_tiles <= '0;
        end else if (frame_start) begin
            kernel_size   <= cfg_kernel_size;
            num_cin_tiles <= cfg_num_cin_tiles;
        end
    end

    // weight_addr = ((cout_tile*K + ky)*K + kx)*num_cin_tiles + cin_tile
    // Moi toan hang duoc mo rong khong dau len 32 bit tuong minh.
    logic [ADDR_W-1:0] rd_addr;

    always_comb begin
        rd_addr = ADDR_W'(
            ((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))
              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)
        );
    end

    logic [WORD_W-1:0] rd_data_q;
    logic              rd_valid_q;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rd_valid_q <= 1'b0;
            rd_data_q  <= '0;
        end else begin
            rd_valid_q <= rd_en;
            if (rd_en)
                rd_data_q <= mem[rd_addr];
        end
    end

    assign load_done = valid_in && ready_in && last_in;
    assign rd_valid  = rd_valid_q;

    // Unpack: weight[i][j] o bit [(i*COUT_TILE + j)*ACT_WIDTH +: ACT_WIDTH]
    genvar gi, gj;
    generate
        for (gi = 0; gi < CIN_TILE; gi++) begin : g_cin
            for (gj = 0; gj < COUT_TILE; gj++) begin : g_cout
                assign rd_weight[gi][gj] = rd_data_q[(gi*COUT_TILE + gj)*ACT_WIDTH +: ACT_WIDTH];
            end
        end
    endgenerate

endmodule
