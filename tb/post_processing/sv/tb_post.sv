// Bench Verilator (self-checking) cho post_processing v4.0.
// Kiem tra chinh nam trong post_sva (SVA, tham chieu doc lap bang longint).
// Tham so dong lenh: +seed=N  +ncyc=N
module tb_post;
    localparam int N = 8;
    logic clk = 1'b0;
    always #5 clk = ~clk;

    logic rst_n;
    logic acc_valid_in;
    logic signed [31:0] acc_in [N-1:0];
    logic signed [31:0] bias_in [N-1:0];
    logic signed [7:0]  skip_in [N-1:0];
    logic        skip_en;
    logic [4:0]  skip_shift;
    logic        relu_bypass;
    logic [4:0]  requant_shift;
    logic signed [7:0] quant_out [N-1:0];
    logic        quant_valid_out;

    post_processing dut (
        .clk(clk), .rst_n(rst_n),
        .acc_valid_in(acc_valid_in), .acc_in(acc_in), .bias_in(bias_in), .skip_in(skip_in),
        .skip_en(skip_en), .skip_shift(skip_shift), .relu_bypass(relu_bypass),
        .requant_shift(requant_shift), .quant_out(quant_out), .quant_valid_out(quant_valid_out)
    );

    post_sva sva (
        .clk(clk), .rst_n(rst_n), .acc_valid_in(acc_valid_in),
        .acc_in(acc_in), .bias_in(bias_in), .skip_in(skip_in),
        .skip_en(skip_en), .skip_shift(skip_shift), .relu_bypass(relu_bypass),
        .requant_shift(requant_shift), .quant_out(quant_out), .quant_valid_out(quant_valid_out),
        .bias_in_done(dut.bias_in_done), .relu_done(dut.relu_done),
        .sum_i(dut.sum), .relu_out_i(dut.relu_out)
    );

`ifdef DBG
    dbg u_dbg(.clk(clk), .rst_n(rst_n), .v(acc_valid_in), .bd(dut.bias_in_done), .acc0(acc_in[0]), .bias0(bias_in[0]),
              .sk0(skip_in[0]), .sen(skip_en), .ssh(skip_shift), .sum0(dut.sum[0]), .st0(dut.skip_term[0]));
`endif
    // ---------------------------------------------------------------- ngau nhien
    logic [63:0] rs;
    function automatic logic [63:0] nxt();
        rs = rs ^ (rs << 13);
        rs = rs ^ (rs >> 7);
        rs = rs ^ (rs << 17);
        return rs;
    endfunction

    function automatic longint rnd_range(input longint lo, input longint hi);
        longint unsigned r;
        r = nxt();
        return lo + longint'(r % longint'(hi - lo + 1));
    endfunction

    function automatic longint clampl(input longint x, input longint lo, input longint hi);
        return x < lo ? lo : (x > hi ? hi : x);
    endfunction

    localparam longint ACC_MAX = 26214400;
    localparam longint I32_MIN = -64'sd2147483648;
    localparam longint I32_MAX =  64'sd2147483647;

    function automatic longint rand_target(input int rsh);
        longint st, low, t;
        int k;
        k = int'(nxt() % 11);
        case (k)
            0: st = -129;  1: st = -128;  2: st = -127;  3: st = -1;  4: st = 0;
            5: st = 1;     6: st = 126;   7: st = 127;   8: st = 128;
            9: st = rnd_range(-300, 300);
            default: st = rnd_range(-1048576, 1048576);
        endcase
        k = int'(nxt() % 3);
        case (k)
            0: low = 0;
            1: low = (64'sd1 <<< rsh) - 1;
            default: low = rnd_range(0, (64'sd1 <<< rsh) - 1);
        endcase
        t = (st <<< rsh) + low;
        if ((t < 0 ? -t : t) > 64'sd4294967295) t = rnd_range(I32_MIN, I32_MAX);
        return t;
    endfunction

    // cau hinh hien tai (persistent)
    logic c_sen, c_byp;
    int   c_ss, c_rs;

    task automatic gen_cfg();
        int k5;
        c_sen = ((nxt() & 64'd1) != 0);
        c_ss  = int'(nxt() % 24);
        c_byp = ((nxt() & 64'd1) != 0);
        k5 = int'(nxt() % 5);
        case (k5)
            0: c_rs = 0;  1: c_rs = 31;  2: c_rs = 8;  3: c_rs = 24;
            default: c_rs = int'(nxt() % 32);
        endcase
    endtask

    task automatic drive_cfg();
        skip_en = c_sen; skip_shift = 5'(c_ss); relu_bypass = c_byp; requant_shift = 5'(c_rs);
    endtask

    task automatic drive_txn(input bit targeted);
        longint sk, t, rem, a, b;
        int k4;
        for (int j = 0; j < N; j++) begin
            k4 = int'(nxt() % 4);
            case (k4)
                0: sk = -128; 1: sk = 127; 2: sk = 0; default: sk = rnd_range(-128, 127);
            endcase
            if (targeted && (nxt() % 100) < 85) begin
                t   = rand_target(c_rs);
                rem = t - (c_sen ? (sk <<< c_ss) : 64'sd0);
                a   = ((nxt() % 10) < 3) ? 64'sd0 : rnd_range(-ACC_MAX, ACC_MAX);
                b   = rem - a;
                if (b < I32_MIN || b > I32_MAX) begin
                    a = clampl(rem, -ACC_MAX, ACC_MAX);
                    b = clampl(rem - a, I32_MIN, I32_MAX);
                end
            end else begin
                a = rnd_range(-ACC_MAX, ACC_MAX);
                b = rnd_range(I32_MIN, I32_MAX);
            end
            acc_in[j]  = 32'(a);
            bias_in[j] = 32'(b);
            skip_in[j] = 8'(sk);
        end
    endtask

    task automatic drive_garbage();
        for (int j = 0; j < N; j++) begin
            acc_in[j]  = 32'(nxt());
            bias_in[j] = 32'(nxt());
            skip_in[j] = 8'(nxt());
        end
    endtask

    // ---------------------------------------------------------------- thong ke
    longint unsigned n_cyc = 0, n_out = 0, n_rst = 0, n_valid_in = 0;
    longint unsigned rbins [2][8];
    initial for (int p = 0; p < 2; p++) for (int s = 0; s < 8; s++) rbins[p][s] = 0;

    always @(posedge clk) begin
        n_cyc++;
        if (rst_n && quant_valid_out) n_out++;
        if (rst_n && acc_valid_in) n_valid_in++;
    end


    // ---- monitor toggle tung bit hai chieu cho acc/bias/skip (doc lap voi coverage cua Verilator)
    logic [31:0] tg_acc_r [N-1:0], tg_acc_f [N-1:0], tg_bias_r [N-1:0], tg_bias_f [N-1:0];
    logic [7:0]  tg_skip_r [N-1:0], tg_skip_f [N-1:0];
    logic [31:0] p_acc [N-1:0], p_bias [N-1:0];
    logic [7:0]  p_skip [N-1:0];
    initial for (int j = 0; j < N; j++) begin
        tg_acc_r[j] = 0; tg_acc_f[j] = 0; tg_bias_r[j] = 0; tg_bias_f[j] = 0; tg_skip_r[j] = 0; tg_skip_f[j] = 0;
        p_acc[j] = 0; p_bias[j] = 0; p_skip[j] = 0;
    end
    always @(posedge clk) begin
        for (int j = 0; j < N; j++) begin
            tg_acc_r[j]  |= ~p_acc[j]  &  acc_in[j];   tg_acc_f[j]  |=  p_acc[j]  & ~acc_in[j];
            tg_bias_r[j] |= ~p_bias[j] &  bias_in[j];  tg_bias_f[j] |=  p_bias[j] & ~bias_in[j];
            tg_skip_r[j] |= ~p_skip[j] &  skip_in[j];  tg_skip_f[j] |=  p_skip[j] & ~skip_in[j];
            p_acc[j] = acc_in[j]; p_bias[j] = bias_in[j]; p_skip[j] = skip_in[j];
        end
    end
    function automatic int cnt_missing();
        int m = 0;
        for (int j = 0; j < N; j++) for (int b = 0; b < 32; b++) begin
            if (!tg_acc_r[j][b]) m++;  if (!tg_acc_f[j][b]) m++;
            if (!tg_bias_r[j][b]) m++; if (!tg_bias_f[j][b]) m++;
            if (b < 8) begin if (!tg_skip_r[j][b]) m++; if (!tg_skip_f[j][b]) m++; end
        end
        return m;
    endfunction

    // ---------------------------------------------------------------- chinh
    longint unsigned seed;
    longint unsigned ncyc;
    int rst_hold;
    int kind;
    int kk;
    real pv;
    int  pchg;      // phan tram doi cau hinh moi cycle

    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("ncyc=%d", ncyc)) ncyc = 200000;
        rs = 64'h9E3779B97F4A7C15 ^ (seed * 64'hD1B54A32D192ED03);
        if (rs == 0) rs = 64'h1;
        rst_n = 1'b0; acc_valid_in = 1'b0; rst_hold = 0; pv = 1.0; pchg = 0;
        gen_cfg(); drive_cfg(); drive_garbage();
        repeat (3) @(negedge clk);
        rst_n = 1'b1;

        for (longint unsigned c = 0; c < ncyc; c++) begin
            @(negedge clk);
            if (c % 250 == 0) begin
                kk = int'(nxt() % 5);
                case (kk) 0: pv = 1.0; 1: pv = 0.8; 2: pv = 0.5; 3: pv = 0.2; default: pv = 0.05; endcase
                kk = int'(nxt() % 5);
                case (kk) 0, 1: pchg = 0; 2: pchg = 2; 3: pchg = 30; default: pchg = 100; endcase
            end
            // nha reset (dong bo canh xuong, REQ-SYS-04)
            if (rst_hold > 0) begin
                rst_hold--;
                if (rst_hold == 0) rst_n = 1'b1;
            end
            if (int'(nxt() % 100) < pchg) gen_cfg();
            drive_cfg();
            if ((real'(nxt() % 10000) / 10000.0) < pv) begin
                acc_valid_in = 1'b1; drive_txn((nxt() & 64'd3) != 0);
            end else begin
                acc_valid_in = 1'b0; drive_garbage();
            end
            // dat reset bat dong bo, 2 kieu: truoc canh len / sau canh len cua cycle nay
            if (rst_hold == 0 && rst_n && (nxt() % 350) == 0) begin
                kind = int'(nxt() % 2);
                rst_hold = 1 + int'(nxt() % 3);
                n_rst++;
                if (kind == 0) begin
                    rbins[0][{quant_valid_out, dut.relu_done, dut.bias_in_done}]++;
                    rst_n = 1'b0;
                end else begin
                    #7;
                    rbins[1][{quant_valid_out, dut.relu_done, dut.bias_in_done}]++;
                    rst_n = 1'b0;
                end
            end
        end
        repeat (8) @(negedge clk);

        begin
            int miss = 0;
            for (int p = 0; p < 2; p++) for (int s = 0; s < 8; s++) if (rbins[p][s] == 0) miss++;
            $display("TOGGLE_MISSING_INPUT_BITS=%0d (acc/bias/skip, 2 chieu, 8 lane)", cnt_missing());
            $display("TB_SUMMARY seed=%0d cycles=%0d valid_in=%0d outputs_checked=%0d resets=%0d reset_bins_missing=%0d soft_hold_viol=%0d soft_rst0_viol=%0d",
                     seed, n_cyc, n_valid_in, n_out, n_rst, miss, sva.n_soft_hold, sva.n_soft_rst0);
            if (n_out == 0) $fatal(1, "TB: khong co ket qua nao duoc kiem (vacuous)");
            $display("TB_DONE");
        end
        $finish;
    end
endmodule
