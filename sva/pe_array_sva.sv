// Assertion cho module `pe_array` (vplan_pe_array.md muc 4). Noi vao wrapper trong tb (tuong duong bind).
module pe_array_sva (
    input logic          clk,
    input logic          rst_n,
    input logic          valid_in,
    input logic [63:0]   act_flat,
    input logic [511:0]  weight_flat,
    input logic [1023:0] product_flat,
    input logic          valid_out,
    input logic [63:0]   pe_valids
);
    genvar i, j;
    generate
        for (i = 0; i < 8; i++) begin : g_row
            for (j = 0; j < 8; j++) begin : g_col
                wire signed [7:0]  a = act_flat[8*i +: 8];
                wire signed [7:0]  w = weight_flat[(8*i + j)*8 +: 8];
                wire signed [15:0] p = product_flat[(8*i + j)*16 +: 16];
                logic signed [7:0] a_q, w_q;           // gia tri o canh len ket thuc cycle N
                always @(posedge clk) begin a_q <= a; w_q <= w; end
                wire signed [15:0] exp_p = a_q * w_q;  // ngu canh 16 bit: toan hang duoc mo rong dau

                // SVA-A1: moi PE [i][j]: product = act[i] * weight[i][j], tre 1 cycle (REQ-PEA-01)
                a_sva_a1_mul: assert property (@(posedge clk) disable iff (!rst_n)
                    valid_in |=> p == exp_p)
                    else $error("SVA-A1 violated: PE[%0d][%0d] product sai", i, j);

                // SVA-A4: giu gia tri khi khong valid (kiem MEM, ke thua REQ-PE-02)
                a_sva_a4_hold: assert property (@(posedge clk) disable iff (!rst_n)
                    !valid_in |=> $stable(p))
                    else $error("SVA-A4 violated: PE[%0d][%0d] khong giu gia tri", i, j);
            end
        end
    endgenerate

    // SVA-A2: valid_out = valid_in tre 1 cycle (REQ-PEA-02)
    a_sva_a2_lat: assert property (@(posedge clk) disable iff (!rst_n)
        valid_in |=> valid_out)
        else $error("SVA-A2 violated: valid_out khong len sau 1 cycle");

    // SVA-A3: khong valid ma (REQ-PEA-02)
    a_sva_a3_nogh: assert property (@(posedge clk) disable iff (!rst_n)
        !valid_in |=> !valid_out)
        else $error("SVA-A3 violated: valid ma");

    // SVA-A6: moi PE cung valid voi mang (Muc 6.6: "moi PE cung do tre")
    a_sva_a6_allpe: assert property (@(posedge clk) disable iff (!rst_n)
        pe_valids == {64{valid_out}})
        else $error("SVA-A6 violated: valid cua mot PE lech voi valid_out");

    // SVA-A5: reset bat dong bo xoa moi dau ra (ke thua REQ-PE-03)
    always @(negedge rst_n) begin
        #1;
        a_sva_a5_async: assert (product_flat == '0 && valid_out == 1'b0 && pe_valids == '0)
            else $error("SVA-A5 violated: reset bat dong bo khong xoa het dau ra ngay");
    end
    always @(posedge clk) if (!rst_n) begin
        a_sva_a5_hold: assert (product_flat == '0 && valid_out == 1'b0 && pe_valids == '0)
            else $error("SVA-A5 violated: dau ra khac 0 trong luc reset");
    end
endmodule
