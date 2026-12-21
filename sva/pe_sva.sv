// Assertion cho module `pe` (vplan_pe.md muc 4). Noi vao DUT trong tb (tuong duong bind).
module pe_sva (
    input logic              clk,
    input logic              rst_n,
    input logic              valid_in,
    input logic signed [7:0] weight_in,
    input logic signed [7:0] act_in,
    input logic signed [15:0] data_out,
    input logic              valid_out
);
    // SVA-01: gia tri nhan dung, co dau (REQ-PE-01)
    a_sva01_mul: assert property (@(posedge clk) disable iff (!rst_n)
        valid_in |=> data_out == 16'(signed'($past(weight_in)) * signed'($past(act_in))))
        else $error("SVA-01 violated: data_out sai");

    // SVA-02: do tre 1 cycle (REQ-PE-01)
    a_sva02_lat: assert property (@(posedge clk) disable iff (!rst_n)
        valid_in |=> valid_out)
        else $error("SVA-02 violated: valid_out khong len sau 1 cycle");

    // SVA-03: khong valid ma (REQ-PE-02)
    a_sva03_nogh: assert property (@(posedge clk) disable iff (!rst_n)
        !valid_in |=> !valid_out)
        else $error("SVA-03 violated: valid ma");

    // SVA-04: giu gia tri khi khong valid (kiem MEM, REQ-PE-02)
    a_sva04_hold: assert property (@(posedge clk) disable iff (!rst_n)
        !valid_in |=> $stable(data_out))
        else $error("SVA-04 violated: data_out khong giu");

    // SVA-05: reset bat dong bo xoa dau ra (REQ-PE-03): ngay sau suon xuong rst_n va suot thoi gian reset
    always @(negedge rst_n) begin
        #1;
        a_sva05_async: assert (data_out == 0 && valid_out == 0)
            else $error("SVA-05 violated: reset bat dong bo khong xoa dau ra ngay");
    end
    always @(posedge clk) if (!rst_n) begin
        a_sva05_hold: assert (data_out == 0 && valid_out == 0)
            else $error("SVA-05 violated: dau ra khac 0 trong luc reset");
    end
endmodule
