module accumulator_bank #(
    parameter COUT_TILE   = 8,
    parameter ADDER_WIDTH = 20,
    parameter ACC_WIDTH   = 32
) (
    input  logic clk,
    input  logic rst_n,
    input  logic tree_valid_in,
    input  logic signed [ADDER_WIDTH-1:0] tree_in [COUT_TILE-1:0],
    input  logic                          first_in,
    input  logic                          last_in,
    output logic signed [ACC_WIDTH-1:0]   acc_out [COUT_TILE-1:0],
    output logic                          acc_out_valid
);
    localparam logic signed [ACC_WIDTH-1:0] ACC_ZERO = '0;
    logic signed [ACC_WIDTH-1:0] acc_reg [COUT_TILE-1:0];
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            acc_out_valid <= 1'b0;
            for (int j = 0; j < COUT_TILE; j++) begin
                acc_reg[j] <= '0;
                acc_out[j] <= '0;
            end
        end else begin
            if (tree_valid_in) begin
                for (int j = 0; j < COUT_TILE; j++) begin
                    acc_reg[j] <= (first_in ? ACC_ZERO : acc_reg[j]) + tree_in[j];
                end
            end
            if (tree_valid_in && last_in) begin
                for (int j = 0; j < COUT_TILE; j++) begin
                    acc_out[j] <= first_in ? tree_in[j] : (acc_reg[j] + tree_in[j]);
                end
                acc_out_valid <= 1'b1;
            end else begin
                acc_out_valid <= 1'b0;
            end
        end
    end
endmodule
