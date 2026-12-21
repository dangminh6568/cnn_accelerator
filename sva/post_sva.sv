// Assertion cho post_processing v4.0 (Verilator, 2 trang thai).
// Tham chieu doc lap: tinh bang longint 64 bit, KHONG dung lai bieu thuc cua RTL.
// Moc doc cau hinh theo Muc 6.9: skip_*@N, relu_bypass@N+1, requant_shift@N+2 (N = cycle acc_valid_in).
module post_sva #(
    parameter int COUT_TILE = 8
) (
    input logic clk,
    input logic rst_n,
    input logic acc_valid_in,
    input logic signed [31:0] acc_in [COUT_TILE-1:0],
    input logic signed [31:0] bias_in [COUT_TILE-1:0],
    input logic signed [7:0]  skip_in [COUT_TILE-1:0],
    input logic        skip_en,
    input logic [4:0]  skip_shift,
    input logic        relu_bypass,
    input logic [4:0]  requant_shift,
    input logic signed [7:0] quant_out [COUT_TILE-1:0],
    input logic        quant_valid_out,
    // tang trong (kiem noi bo, chat hon hop dong cong)
    input logic        bias_in_done,
    input logic        relu_done,
    input logic signed [32:0] sum_i [COUT_TILE-1:0],
    input logic signed [32:0] relu_out_i [COUT_TILE-1:0]
);
    longint unsigned n_soft_hold = 0;

    // so chu ky ke tu khi nha reset (bao hoa o 3): $past(.,3) chi hop le khi >= 3
    logic [1:0] warm;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) warm <= 2'd0;
        else if (warm != 2'd3) warm <= warm + 2'd1;

    function automatic longint sum_f(input longint a, input longint b, input longint s,
                                     input bit sen, input int ssh);
        longint t;
        t = sen ? (s <<< ssh) : 64'sd0;
        return a + b + t;
    endfunction

    function automatic longint relu_f(input longint s, input bit byp);
        return (byp || s >= 0) ? s : 64'sd0;
    endfunction

    function automatic longint out_f(input longint a, input int rsh);
        longint sh;
        sh = a >>> rsh;
        if (sh > 127)  return 127;
        if (sh < -128) return -128;
        return sh;
    endfunction

    // SVA-P1: do tre valid dung 3 cycle, khong co valid ma
    assert property (@(posedge clk) disable iff (!rst_n)
        (warm == 2'd3) |-> (quant_valid_out == $past(acc_valid_in, 3)))
        else $error("SVA-P1: quant_valid_out != acc_valid_in tre 3 cycle");
    assert property (@(posedge clk) disable iff (!rst_n)
        (warm != 2'd3) |-> !quant_valid_out)
        else $error("SVA-P1b: valid ma sau reset (giao dich bi huy van ra)");

    // SVA-P2: gia tri dung theo Muc 4.2 voi moc doc cau hinh cua tung tang
    generate
        for (genvar j = 0; j < COUT_TILE; j++) begin : g_lane
            assert property (@(posedge clk) disable iff (!rst_n)
                (warm == 2'd3 && quant_valid_out) |->
                    (quant_out[j] == out_f(relu_f(sum_f($past(acc_in[j], 3), $past(bias_in[j], 3),
                                                        $past(skip_in[j], 3), $past(skip_en, 3),
                                                        int'($past(skip_shift, 3))),
                                                  $past(relu_bypass, 2)),
                                           int'($past(requant_shift, 1)))))
                else $error("SVA-P2: lane %0d sai", j);

            // SVA-P5 (noi bo): sum o tang 1, relu_out o tang 2
            assert property (@(posedge clk) disable iff (!rst_n)
                (warm >= 2'd1 && bias_in_done) |->
                    (sum_i[j] == sum_f($past(acc_in[j], 1), $past(bias_in[j], 1), $past(skip_in[j], 1),
                                       $past(skip_en, 1), int'($past(skip_shift, 1)))))
                else $error("SVA-P5a: sum lane %0d sai", j);
            assert property (@(posedge clk) disable iff (!rst_n)
                (warm >= 2'd2 && relu_done) |->
                    (relu_out_i[j] == relu_f(sum_f($past(acc_in[j], 2), $past(bias_in[j], 2), $past(skip_in[j], 2),
                                                   $past(skip_en, 2), int'($past(skip_shift, 2))),
                                             $past(relu_bypass, 1))))
                else $error("SVA-P5b: relu_out lane %0d sai", j);

            // SVA-P3: ReLU bat (relu_bypass@N+1 = 0) thi dau ra >= 0 (hop dong doc lap voi tham chieu)
            assert property (@(posedge clk) disable iff (!rst_n)
                (warm == 2'd3 && quant_valid_out && !$past(relu_bypass, 2)) |-> (quant_out[j] >= 0))
                else $error("SVA-P3: ReLU bat nhung dau ra am (lane %0d)", j);
        end
    endgenerate

    // SVA-P4: co valid noi bo
    assert property (@(posedge clk) disable iff (!rst_n)
        (warm >= 2'd1) |-> (bias_in_done == $past(acc_valid_in, 1)))
        else $error("SVA-P4a: bias_in_done != acc_valid_in tre 1");
    assert property (@(posedge clk) disable iff (!rst_n)
        (warm >= 2'd2) |-> (relu_done == $past(acc_valid_in, 2)))
        else $error("SVA-P4b: relu_done != acc_valid_in tre 2");

    // SVA-P6: reset bat dong bo xoa NGAY (kiem sau 1 time unit)
    always @(negedge rst_n) begin
        #1;
        assert (quant_valid_out === 1'b0 && bias_in_done === 1'b0 && relu_done === 1'b0)
            else $error("SVA-P6: reset khong xoa co valid ngay lap tuc");
    end

    // SVA-P7 (kiem mem): khi quant_valid_out = 0, quant_out giu nguyen; neu co reset bat dong bo
    // xen giua hai canh clock (ke ca xung ngan khong co canh clock) thi quant_out phai ve 0.
    logic signed [7:0] q_prev [COUT_TILE-1:0];
    logic prev_ok = 1'b0;
    logic rst_seen = 1'b0;
    longint unsigned n_soft_rst0 = 0;
    always @(negedge rst_n) rst_seen = 1'b1;
    always @(posedge clk) begin
        if (prev_ok && !quant_valid_out)
            for (int j = 0; j < COUT_TILE; j++) begin
                if (rst_seen) begin
                    if (quant_out[j] !== 8'sd0) n_soft_rst0++;
                end else if (rst_n && quant_out[j] !== q_prev[j]) n_soft_hold++;
            end
        for (int j = 0; j < COUT_TILE; j++) q_prev[j] <= quant_out[j];
        prev_ok <= rst_n;
        rst_seen = 1'b0;
    end
endmodule
