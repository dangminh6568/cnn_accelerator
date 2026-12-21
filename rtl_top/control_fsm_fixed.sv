// control_fsm v4.0
// Them state S_LOAD_SKIP (chi vao khi cfg_skip_en = 1), cong cfg_skip_en,
// skip_load_done. Counter tile 3 bit, cfg_num_* 4 bit, bias_rd_base 6 bit.
module control_fsm #(
    parameter int MAX_CIN          = 64,
    parameter int MAX_COUT         = 64,
    parameter int CIN_TILE         = 8,
    parameter int COUT_TILE        = 8,
    parameter int K_MAX            = 5,
    parameter int MAX_DIM          = 256,
    parameter int PIPE_DELAY_TREE  = 5,
    parameter int PIPE_DELAY_TOTAL = 9,

    localparam int DIM_W   = $clog2(MAX_DIM) + 2,
    localparam int BADDR_W = $clog2(MAX_COUT)      // rd_base width cho bias_mem
)(
    input  logic clk, rst_n,

    // Tu cfg_reg_block
    input  logic              frame_start,
    input  logic [2:0]        cfg_kernel_size,
    input  logic [3:0]        cfg_num_cin_tiles,
    input  logic [3:0]        cfg_num_cout_tiles,
    input  logic [DIM_W-1:0]  cfg_out_h,
    input  logic [DIM_W-1:0]  cfg_out_w,
    input  logic              cfg_skip_en,          // doc o loi ra cua S_LOAD_BIAS

    // Trang thai tra ve cfg_reg_block
    output logic              busy,
    output logic              done,

    input  logic weight_load_done,   // = weight_mem.load_done
    input  logic bias_load_done,     // = bias_mem.load_done
    input  logic skip_load_done,     // = skip_mem.load_done

    // Dieu khien line_buffer + weight_mem (doc chung 1 tap)
    output logic              tap_rd_en,
    output logic [DIM_W-1:0]  oy, ox,
    output logic [2:0]        ky, kx,
    output logic [2:0]        cin_tile_cnt,
    output logic [2:0]        cout_tile_cnt,

    input  logic              window_ready,     // tu line_buffer

    // Dieu khien bias_mem (skip_mem dung bias_rd_en AND cfg_skip_en o top)
    output logic                bias_rd_en,
    output logic [BADDR_W-1:0]  bias_rd_base,

    // Ra accumulator_bank, co tre khop PIPE_DELAY_TREE
    output logic first_in_acc,
    output logic last_in_acc,

    // Tu output_fifo
    input  logic ofifo_almost_full
);

typedef enum logic [2:0] {
    S_IDLE        = 3'd0,
    S_LOAD_WEIGHT = 3'd1,
    S_LOAD_BIAS   = 3'd2,
    S_RUN         = 3'd3,
    S_DRAIN       = 3'd4,
    S_DONE        = 3'd5,
    S_LOAD_SKIP   = 3'd6
} fsm_t;

// register
logic [2:0]       cin_tile_cnt_d,  cin_tile_cnt_q;
logic [2:0]       cout_tile_cnt_d, cout_tile_cnt_q;
logic [DIM_W-1:0] ox_cnt_d, ox_cnt_q;
logic [DIM_W-1:0] oy_cnt_d, oy_cnt_q;
logic [4:0]       kx_cnt_d, kx_cnt_q;
logic [4:0]       ky_cnt_d, ky_cnt_q;
logic [3:0]       drain_cnt_d, drain_cnt_q;
fsm_t             fsm_d, fsm_q;

always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        cin_tile_cnt_q  <= '0;
        cout_tile_cnt_q <= '0;
        ox_cnt_q        <= '0;
        oy_cnt_q        <= '0;
        kx_cnt_q        <= '0;
        ky_cnt_q        <= '0;
        drain_cnt_q     <= '0;
        fsm_q           <= S_IDLE;
    end else begin
        cin_tile_cnt_q  <= cin_tile_cnt_d;
        cout_tile_cnt_q <= cout_tile_cnt_d;
        ox_cnt_q        <= ox_cnt_d;
        oy_cnt_q        <= oy_cnt_d;
        kx_cnt_q        <= kx_cnt_d;
        ky_cnt_q        <= ky_cnt_d;
        drain_cnt_q     <= drain_cnt_d;
        fsm_q           <= fsm_d;
    end
end

// Co tre khop cho accumulator_bank va bias_mem (sau PIPE_DELAY_TREE cycle)
logic first_in_kernel;
assign first_in_kernel = (ky_cnt_q == 0) &&
                         (kx_cnt_q == 0) &&
                         (cin_tile_cnt_q == 0);

logic last_in_kernel;
assign last_in_kernel = (ky_cnt_q       == cfg_kernel_size - 1) &&
                        (kx_cnt_q       == cfg_kernel_size - 1) &&
                        (cin_tile_cnt_q == cfg_num_cin_tiles - 1);

logic first_pipe_d[PIPE_DELAY_TREE-1:0], first_pipe_q[PIPE_DELAY_TREE-1:0];
assign first_pipe_d[0] = tap_rd_en && first_in_kernel;

logic last_pipe_d[PIPE_DELAY_TREE-1:0], last_pipe_q[PIPE_DELAY_TREE-1:0];
assign last_pipe_d[0] = tap_rd_en && last_in_kernel;

logic [2:0] delay_cout_cnt_bias_d[PIPE_DELAY_TREE-1:0], delay_cout_cnt_bias_q[PIPE_DELAY_TREE-1:0];
assign delay_cout_cnt_bias_d[0] = cout_tile_cnt_q;

genvar gi;
generate
    for (gi = 1; gi < PIPE_DELAY_TREE; gi++) begin : g_pipe
        assign first_pipe_d[gi]            = first_pipe_q[gi-1];
        assign last_pipe_d[gi]             = last_pipe_q[gi-1];
        assign delay_cout_cnt_bias_d[gi]   = delay_cout_cnt_bias_q[gi-1];
    end
endgenerate

always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
        for (int k = 0; k < PIPE_DELAY_TREE; k++) begin
            first_pipe_q[k]            <= 1'b0;
            last_pipe_q[k]             <= 1'b0;
            delay_cout_cnt_bias_q[k]   <= '0;
        end
    end else begin
        for (int k = 0; k < PIPE_DELAY_TREE; k++) begin
            first_pipe_q[k]            <= first_pipe_d[k];
            last_pipe_q[k]             <= last_pipe_d[k];
            delay_cout_cnt_bias_q[k]   <= delay_cout_cnt_bias_d[k];
        end
    end
end

logic at_group_boundary;
assign at_group_boundary = (cin_tile_cnt_q == 0 && kx_cnt_q == 0 && ky_cnt_q == 0);
// FIX OI-02 (BUG-LBUF-01): max_row_needed trong line_buffer la thanh ghi tre 1 cycle so voi oy => window_ready cu o cycle ngay sau khi oy doi.
// Them 1 cycle cho phep sau moi lan oy doi (so sanh hai thanh ghi cuc bo, khong tao duong to hop tu line_buffer).
logic [DIM_W-1:0] oy_prev_q;
always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) oy_prev_q <= '0;
    else        oy_prev_q <= oy_cnt_q;
end
logic oy_settling;
assign oy_settling = (oy_cnt_q != oy_prev_q);
logic s_run_stall;
assign s_run_stall = (at_group_boundary && ofifo_almost_full) || (!window_ready) || oy_settling;

always_comb begin

    tap_rd_en       = 0;
    cin_tile_cnt_d  = cin_tile_cnt_q;
    cout_tile_cnt_d = cout_tile_cnt_q;
    ox_cnt_d        = ox_cnt_q;
    oy_cnt_d        = oy_cnt_q;
    kx_cnt_d        = kx_cnt_q;
    ky_cnt_d        = ky_cnt_q;
    drain_cnt_d     = drain_cnt_q;
    busy            = 0;
    done            = 0;

    unique case (fsm_q)

    S_IDLE : begin
        cin_tile_cnt_d  = '0;
        cout_tile_cnt_d = '0;
        ox_cnt_d        = '0;
        oy_cnt_d        = '0;
        kx_cnt_d        = '0;
        ky_cnt_d        = '0;
        drain_cnt_d     = '0;
        busy            = '0;
        tap_rd_en       = '0;
    end

    S_LOAD_WEIGHT : begin
        busy = '1;
    end

    S_LOAD_BIAS : begin
        busy = '1;
    end

    S_LOAD_SKIP : begin
        busy = '1;
    end

    S_RUN : begin
        busy = 1;
        if (!s_run_stall) begin
            tap_rd_en = 1;
            cin_tile_cnt_d = cin_tile_cnt_q + 1'b1;

            if (cin_tile_cnt_q == cfg_num_cin_tiles - 1) begin
                cin_tile_cnt_d = 0;
                kx_cnt_d       = kx_cnt_q + 1'b1;

                if (kx_cnt_q == cfg_kernel_size - 1) begin
                    kx_cnt_d = '0;
                    ky_cnt_d = ky_cnt_q + 1'b1;

                    if (ky_cnt_q == cfg_kernel_size - 1) begin
                        ky_cnt_d        = '0;
                        cout_tile_cnt_d = cout_tile_cnt_q + 1'b1;

                        if (cout_tile_cnt_q == cfg_num_cout_tiles - 1) begin
                            cout_tile_cnt_d = '0;
                            ox_cnt_d        = ox_cnt_q + 1'b1;

                            if (ox_cnt_q == cfg_out_w - 1) begin
                                ox_cnt_d = '0;
                                oy_cnt_d = oy_cnt_q + 1'b1;
                            end
                        end
                    end
                end
            end
        end else begin
            tap_rd_en = 0;
        end
    end

    S_DRAIN : begin
        busy        = 1;
        drain_cnt_d = drain_cnt_q + 1'b1;
    end

    S_DONE : begin
        drain_cnt_d = 0;
        done = 1;
        busy = 0;
    end

    default : ;

    endcase
end

// next FSM
always_comb begin
    fsm_d = fsm_q;   // mac dinh: giu nguyen
    unique case (fsm_q)
        S_IDLE:        if (frame_start)       fsm_d = S_LOAD_WEIGHT;
        S_LOAD_WEIGHT: if (weight_load_done)  fsm_d = S_LOAD_BIAS;
        S_LOAD_BIAS:   if (bias_load_done)    fsm_d = cfg_skip_en ? S_LOAD_SKIP : S_RUN;
        S_LOAD_SKIP:   if (skip_load_done)    fsm_d = S_RUN;
        S_RUN:         if (!s_run_stall && last_in_kernel &&
                          (cout_tile_cnt_q == cfg_num_cout_tiles - 1) &&
                          (ox_cnt_q == cfg_out_w - 1) &&
                          (oy_cnt_q == cfg_out_h - 1))
                                              fsm_d = S_DRAIN;
        S_DRAIN:       if (drain_cnt_q == PIPE_DELAY_TOTAL) fsm_d = S_DONE;
        S_DONE:                               fsm_d = S_IDLE;
        default:                              fsm_d = S_IDLE;
    endcase
end

// gan ngo ra
always_comb begin
    ox            = ox_cnt_q;
    oy            = oy_cnt_q;
    kx            = kx_cnt_q[2:0];
    ky            = ky_cnt_q[2:0];
    cin_tile_cnt  = cin_tile_cnt_q;
    cout_tile_cnt = cout_tile_cnt_q;
    first_in_acc  = first_pipe_q[PIPE_DELAY_TREE-1];
    last_in_acc   = last_pipe_q[PIPE_DELAY_TREE-1];
    bias_rd_en    = last_pipe_q[PIPE_DELAY_TREE-1];
    bias_rd_base  = BADDR_W'(delay_cout_cnt_bias_q[PIPE_DELAY_TREE-1] * COUT_TILE);
end

endmodule
