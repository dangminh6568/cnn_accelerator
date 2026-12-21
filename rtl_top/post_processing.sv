// post_processing v4.0: ADD_BIAS(+SKIP) -> RELU (bypass) -> REQUANT + SATURATE
// Latency 3. Spec: CONVX v4.0 Muc 4.2, 6.9
module post_processing #(
    parameter int COUT_TILE  = 8,
    parameter int ACC_WIDTH  = 32,
    parameter int SKIP_WIDTH = 8,
    parameter int QUANT_OUT  = 8
) (
    input  logic clk,
    input  logic rst_n,

    input  logic acc_valid_in,
    input  logic signed [ACC_WIDTH-1:0]  acc_in   [COUT_TILE-1:0],
    input  logic signed [ACC_WIDTH-1:0]  bias_in  [COUT_TILE-1:0],
    input  logic signed [SKIP_WIDTH-1:0] skip_in  [COUT_TILE-1:0],

    input  logic       skip_en,        // doc o tang 1
    input  logic [4:0] skip_shift,     // doc o tang 1, hop le 0..23
    input  logic       relu_bypass,    // doc o tang 2
    input  logic [4:0] requant_shift,  // doc o tang 3

    output logic signed [QUANT_OUT-1:0] quant_out [COUT_TILE-1:0],
    output logic quant_valid_out
);

    // Nguong bao hoa suy ra tu QUANT_OUT (8 bit -> 127 / -128)
    localparam int MAX_VAL = (1 << (QUANT_OUT - 1)) - 1;
    localparam int MIN_VAL = -(1 << (QUANT_OUT - 1));

    // ---------------- Stage 1: ADD_BIAS (+ SKIP) ----------------
    logic signed [ACC_WIDTH:0] skip_ext  [COUT_TILE-1:0];  // skip mo rong dau
    logic signed [ACC_WIDTH:0] skip_term [COUT_TILE-1:0];
    logic signed [ACC_WIDTH:0] sum       [COUT_TILE-1:0];
    logic bias_in_done;

    // Dung if/else + bien co dau tuong minh, KHONG dung ternary voi literal
    // khong kich thuoc (tranh mau loi BUG-ACC-01).
    always_comb begin
        for (int i = 0; i < COUT_TILE; i++) begin
            skip_ext[i] = skip_in[i];                  // gan co dau -> mo rong dau
            if (skip_en)
                skip_term[i] = skip_ext[i] <<< skip_shift;
            else
                skip_term[i] = '0;                     // skip_in (ke ca X) bi bo qua
        end
    end

    // ---------------- Stage 2: RELU ----------------
    logic signed [ACC_WIDTH:0] relu_out [COUT_TILE-1:0];
    logic relu_done;

    // ---------------- Stage 3: REQUANT + SATURATE ----------------
    logic signed [ACC_WIDTH:0] shifted [COUT_TILE-1:0];

    always_comb begin
        for (int i = 0; i < COUT_TILE; i++) begin
            shifted[i] = relu_out[i] >>> requant_shift;   // dich phai SO HOC (floor)
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            quant_valid_out <= 1'b0;
            bias_in_done    <= 1'b0;
            relu_done       <= 1'b0;
            for (int i = 0; i < COUT_TILE; i++) begin
                sum[i]       <= '0;
                relu_out[i]  <= '0;
                quant_out[i] <= '0;
            end
        end else begin
            // Stage 1
            if (acc_valid_in) begin
                for (int i = 0; i < COUT_TILE; i++) begin
                    sum[i] <= acc_in[i] + bias_in[i] + skip_term[i];
                end
            end
            bias_in_done <= acc_valid_in;

            // Stage 2
            if (bias_in_done) begin
                for (int i = 0; i < COUT_TILE; i++) begin
                    if (relu_bypass || (sum[i] >= 0))
                        relu_out[i] <= sum[i];
                    else
                        relu_out[i] <= '0;
                end
            end
            relu_done <= bias_in_done;

            // Stage 3
            if (relu_done) begin
                for (int i = 0; i < COUT_TILE; i++) begin
                    if (shifted[i] > MAX_VAL)
                        quant_out[i] <= QUANT_OUT'(MAX_VAL);
                    else if (shifted[i] < MIN_VAL)
                        quant_out[i] <= QUANT_OUT'(MIN_VAL);
                    else
                        quant_out[i] <= QUANT_OUT'(shifted[i]);
                end
            end
            quant_valid_out <= relu_done;
        end
    end

endmodule
