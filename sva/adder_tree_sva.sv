// Assertion cho `adder_tree` (vplan_adder_tree.md muc 4). Noi vao wrapper trong tb (tuong duong bind).
module adder_tree_sva (
    input logic          clk,
    input logic          rst_n,
    input logic          pe_valid_in,
    input logic [1023:0] pe_flat,
    input logic [159:0]  tree_flat,
    input logic          tree_out_valid,
    input logic [543:0]  stg1_flat,
    input logic [287:0]  stg2_flat,
    input logic          v1,
    input logic          v2
);
    // tong cot j cua pe_flat (mo rong dau len 20 bit)
    function automatic logic signed [19:0] colsum(input logic [1023:0] pf, input int j);
        logic signed [19:0] acc;
        acc = '0;
        for (int i = 0; i < 8; i++) acc = acc + 20'(signed'(pf[(8*i + j)*16 +: 16]));
        return acc;
    endfunction

    // dem so canh clk sach (rst_n = 1) ke tu khi nha reset; >= 3 thi lich su 3 cycle truoc la hop le
    logic [1:0] since;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) since <= 2'd0;
        else if (since != 2'd3) since <= since + 2'd1;

    // SVA-T1: tree_out_valid = pe_valid_in tre dung 3 cycle (REQ-TREE-02), ca hai chieu (khong valid ma)
    a_sva_t1_lat: assert property (@(posedge clk) disable iff (!rst_n)
        since == 2'd3 |-> (tree_out_valid == $past(pe_valid_in, 3)))
        else $error("SVA-T1 violated: tree_out_valid khac pe_valid_in tre 3 cycle");

    // SVA-T2: gia tri (REQ-TREE-01), moi cot
    genvar j;
    generate
        for (j = 0; j < 8; j++) begin : g_col
            a_sva_t2_sum: assert property (@(posedge clk) disable iff (!rst_n)
                (since == 2'd3 && $past(pe_valid_in, 3)) |-> (signed'(tree_flat[20*j +: 20]) == colsum($past(pe_flat, 3), j)))
                else $error("SVA-T2 violated: cot %0d tong sai", j);
        end
    endgenerate

    // SVA-T3: tree_out chi doi khi tree_out_valid (hold, REQ-TREE-03)
    a_sva_t3_hold: assert property (@(posedge clk) disable iff (!rst_n)
        $changed(tree_flat) |-> tree_out_valid)
        else $error("SVA-T3 violated: tree_out doi khi khong valid");

    // SVA-T4: tung tang giu du lieu khi khong valid (REQ-TREE-03): valid o cycle ke tiep = co cap nhat
    a_sva_t4_s1: assert property (@(posedge clk) disable iff (!rst_n)
        $changed(stg1_flat) |-> v1)
        else $error("SVA-T4 violated: stg1 doi khi khong valid");
    a_sva_t4_s2: assert property (@(posedge clk) disable iff (!rst_n)
        $changed(stg2_flat) |-> v2)
        else $error("SVA-T4 violated: stg2 doi khi khong valid");

    // SVA-T5: reset bat dong bo xoa ngay (kiem o moi thay doi, khong can canh clk)
    always @(negedge rst_n) begin
        #0.1;
        a_sva_t5_rst: assert (tree_out_valid === 1'b0 && v1 === 1'b0 && v2 === 1'b0 && tree_flat === '0)
            else $error("SVA-T5 violated: reset khong xoa ngay");
    end
endmodule
