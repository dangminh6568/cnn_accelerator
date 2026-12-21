// Assertion cho `accumulator_bank` (vplan_accumulator_bank.md muc 4). Noi vao wrapper trong tb (tuong duong bind).
// Mo hinh bong (shadow) DOC LAP voi RTL, tinh bang so 64 bit CO DAU tuong minh, de khong lap lai loi mo rong dau.
module accumulator_bank_sva (
    input logic          clk,
    input logic          rst_n,
    input logic          tree_valid_in,
    input logic [159:0]  tree_flat,
    input logic          first_in,
    input logic          last_in,
    input logic [255:0]  acc_flat,
    input logic          acc_out_valid,
    input logic [255:0]  accreg_flat
);
    logic signed [63:0] sh  [8];     // tong dang chay theo REQ-ACC-01
    logic signed [63:0] exq [8];     // gia tri mong doi cua acc_out theo REQ-ACC-02/03 (nap o canh len cua tap cuoi)
    logic               have_tap;    // da co tap valid nao ke tu reset
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            have_tap <= 1'b0;
            for (int j = 0; j < 8; j++) begin sh[j] <= 64'sd0; exq[j] <= 64'sd0; end
        end else if (tree_valid_in) begin
            have_tap <= 1'b1;
            for (int j = 0; j < 8; j++) begin
                logic signed [63:0] base, t;
                base = first_in ? 64'sd0 : sh[j];
                t    = 64'(signed'(tree_flat[20*j +: 20]));
                sh[j] <= base + t;
                if (last_in) exq[j] <= base + t;
            end
        end
    end

    // SVA-C1: acc_out_valid = (tree_valid_in && last_in) tre 1 cycle, khong valid ma (REQ-ACC-02)
    a_sva_c1: assert property (@(posedge clk) disable iff (!rst_n)
        have_tap |-> (acc_out_valid == 1'b0 || $past(tree_valid_in && last_in)))
        else $error("SVA-C1 violated: valid ma");
    a_sva_c1b: assert property (@(posedge clk) disable iff (!rst_n)
        $past(tree_valid_in && last_in && rst_n) |-> acc_out_valid)
        else $error("SVA-C1 violated: thieu acc_out_valid sau tap cuoi");

    genvar j;
    generate
        for (j = 0; j < 8; j++) begin : g_col
            // SVA-C2: acc_out dung khi valid (REQ-ACC-02, 03), moi cot
            a_sva_c2: assert property (@(posedge clk) disable iff (!rst_n)
                acc_out_valid |-> (signed'(acc_flat[32*j +: 32]) == exq[j]))
                else $error("SVA-C2 violated: cot %0d acc_out sai", j);
            // SVA-C3: acc_reg bang tong dang chay (REQ-ACC-01), sau tap valid dau tien
            a_sva_c3: assert property (@(posedge clk) disable iff (!rst_n)
                have_tap |-> (signed'(accreg_flat[32*j +: 32]) == sh[j]))
                else $error("SVA-C3 violated: cot %0d acc_reg sai", j);
        end
    endgenerate

    // SVA-C4: acc_reg chi doi khi co tap valid o cycle truoc (REQ-ACC-04)
    a_sva_c4: assert property (@(posedge clk) disable iff (!rst_n)
        $changed(accreg_flat) |-> $past(tree_valid_in))
        else $error("SVA-C4 violated: acc_reg doi khi khong valid");

    // SVA-C5 (kiem MEM, spec im lang): acc_out giu nguyen khi khong co acc_out_valid
    a_sva_c5: assert property (@(posedge clk) disable iff (!rst_n)
        $changed(acc_flat) |-> acc_out_valid)
        else $error("SVA-C5 violated: acc_out doi khi khong valid (kiem mem)");

    // SVA-C6: reset bat dong bo ve 0 ngay (acc_out_valid cung; du lieu la kiem mem)
    always @(negedge rst_n) begin
        #0.1;
        a_sva_c6: assert (acc_out_valid === 1'b0 && acc_flat === '0 && accreg_flat === '0)
            else $error("SVA-C6 violated: reset khong xoa ngay");
    end
endmodule
