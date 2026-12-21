// Bench Verilator (self-checking) cho cfg_reg_block v4.0. Tham so: +seed=N +ncyc=N
module tb_cfg;
    logic clk = 1'b0;
    always #5 clk = ~clk;

    logic rst_n, wen, ren, busy_in, done_in;
    logic [7:0] addr; logic [31:0] wdata;
    wire  [31:0] rdata;
    wire frame_start, soft_reset, cfg_error;
    wire [2:0] cfg_kernel_size; wire [1:0] cfg_stride; wire cfg_pad_mode;
    wire [7:0] cfg_in_channels, cfg_out_channels; wire [9:0] cfg_in_height, cfg_in_width;
    wire [4:0] cfg_requant_shift; wire cfg_relu_bypass, cfg_skip_en; wire [4:0] cfg_skip_shift;
    wire [3:0] cfg_num_cin_tiles, cfg_num_cout_tiles; wire [9:0] cfg_out_h, cfg_out_w; wire [2:0] cfg_pad_top, cfg_pad_left;

    cfg_reg_block dut (.*);
    cfg_sva sva (.*, .done_i(dut.done));

    logic [63:0] rs;
    function automatic logic [63:0] nxt();
        rs = rs ^ (rs << 13); rs = rs ^ (rs >> 7); rs = rs ^ (rs << 17);
        return rs;
    endfunction
    function automatic int rnd(input int n);
        logic [63:0] r;
        r = nxt();
        return int'(r % 64'(n));
    endfunction

    longint unsigned n_cyc = 0, n_fs = 0, n_soft = 0, n_wr = 0, n_rd = 0, n_rst = 0, n_done = 0, n_errcyc = 0, n_fs_blocked = 0;
    longint unsigned rctx [3][2];
    initial for (int p = 0; p < 3; p++) for (int q = 0; q < 2; q++) rctx[p][q] = 0;
    always @(posedge clk) begin
        n_cyc++;
        if (rst_n && frame_start) n_fs++;
        if (rst_n && soft_reset) n_soft++;
        if (rst_n && wen) n_wr++;
        if (rst_n && ren) n_rd++;
        if (rst_n && cfg_error) n_errcyc++;
        if (rst_n && wen && addr == 0 && wdata[0] && cfg_error) n_fs_blocked++;
        if (rst_n && dut.done) n_done++;
    end

    longint unsigned seed, ncyc;
    int busy_left = 0;

    // moi cycle: lai dau vao o canh xuong, cho den canh xuong ke tiep
    task automatic cyc(input bit w, input [7:0] a, input [31:0] d, input bit r);
        wen = w; addr = a; wdata = d; ren = r;
        busy_in = busy_left > 0;
        done_in = (busy_left == 1) || (rnd(60) == 0);
        if (busy_left > 0) busy_left--;
        @(negedge clk);
    endtask
    // ghi nho FSM gia lap: START hop le => busy
    task automatic wcfg(input [7:0] a, input [31:0] d);
        if (busy_left == 0) cyc(1, a, d, 0); else cyc(0, a, d, 0);
    endtask
    task automatic idle_cyc();
        cyc(0, 8'(rnd(256)), 32'(nxt()), 0);
    endtask

    function automatic logic [31:0] w0(int k, int s, int p); return 32'(k) | (32'(s) << 3) | (32'(p) << 5); endfunction
    function automatic logic [31:0] w1(int i, int o); return 32'(i & 255) | (32'(o & 255) << 8); endfunction
    function automatic logic [31:0] w2(int h, int w); return 32'(h & 1023) | (32'(w & 1023) << 10); endfunction

    task automatic do_reset(input int kind);
        n_rst++;
        rctx[kind][dut.done]++;
        if (kind == 0) begin rst_n = 0; @(negedge clk); rst_n = 1; end
        else if (kind == 1) begin #7; rst_n = 0; #2; rst_n = 1; end   // sau canh len, xung ngan
        else begin rst_n = 0; repeat (2) @(negedge clk); rst_n = 1; end
        busy_left = 0;
    endtask

    int h, v, k, s, p, kind;
    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("ncyc=%d", ncyc)) ncyc = 100000;
        rs = 64'h9E3779B97F4A7C15 ^ (seed * 64'hD1B54A32D192ED03);
        for (int i = 0; i < 8; i++) void'(nxt());
        rst_n = 1'b0; wen = 0; ren = 0; addr = 0; wdata = 0; busy_in = 0; done_in = 0;
        @(negedge clk); @(negedge clk);
        rst_n = 1'b1;
        @(negedge clk);

        // 1. quet dan xuat: moi (pad, K, stride) x moi kich thuoc 1..256
        cyc(1, 8'h0C, w1(8, 8), 0);
        for (p = 0; p < 2; p++) for (k = 1; k <= 5; k += 2) for (s = 1; s <= 2; s++) begin
            cyc(1, 8'h08, w0(k, s, p), 0);
            for (int i = 1; i <= 256; i++) begin
                cyc(1, 8'h10, w2(i, (seed % 2 == 0) ? 257 - i : ((i * 37) % 256) + 1), 0);
                if (i % 50 == 0) cyc(0, 8'h04, 0, 1);
            end
        end
        // 2. quet loi toan dai tung truong (khong chi trong dai hop le)
        cyc(1, 8'h08, w0(3, 1, 1), 0); cyc(1, 8'h0C, w1(8, 8), 0); cyc(1, 8'h10, w2(8, 8), 0);
        for (p = 0; p < 2; p++) for (k = 0; k < 8; k++) for (s = 0; s < 4; s++) cyc(1, 8'h08, w0(k, s, p), 0);
        cyc(1, 8'h08, w0(3, 1, 1), 0);
        for (int i = 0; i < 256; i++) begin cyc(1, 8'h0C, w1(i, 8), 0); cyc(1, 8'h0C, w1(8, i), 0); cyc(1, 8'h0C, w1(i, 255 - i), 0); end
        cyc(1, 8'h0C, w1(8, 8), 0);
        for (int i = 0; i < 1024; i++) begin cyc(1, 8'h10, w2(i, 8), 0); cyc(1, 8'h10, w2(8, i), 0); cyc(1, 8'h10, w2(i, 1023 - i), 0); end
        cyc(1, 8'h10, w2(8, 8), 0);
        for (int en = 0; en < 2; en++) for (int ss = 0; ss < 32; ss++) begin cyc(1, 8'h18, 32'(en << 1) | (32'(ss) << 2) | 32'(rnd(2)), 0); cyc(0, 0, 0, 0); end
        for (int i = 0; i < 64; i++) begin cyc(1, 8'h0C, w1(i + 1, 64 - i), 0); end
        for (int i = 0; i < 300; i++) begin cyc(1, 8'h14, 32'(nxt()), 0); cyc(0, 8'(rnd(256)), 32'(nxt()), 1); end
        // 3. ngau nhien co rang buoc (busy => khong ghi cau hinh, khong START)
        for (longint unsigned it = 0; it < ncyc; it++) begin
            int ph, r, wr_sel;
            ph = int'((it / 4000) % 4);
            r = rnd(100);
            if (rnd(500) == 0) begin do_reset(rnd(3)); end
            else if (r < (ph == 2 ? 6 : 25) && busy_left == 0) begin
                wr_sel = rnd(5);
                case (wr_sel)
                    0: cyc(1, 8'h08, (rnd(4) != 0) ? w0(1 + 2 * rnd(3), 1 + rnd(2), rnd(2)) : 32'(nxt()), rnd(2));
                    1: cyc(1, 8'h0C, (rnd(4) != 0) ? w1(1 + rnd(64), 1 + rnd(64)) : 32'(nxt()), rnd(2));
                    2: cyc(1, 8'h10, (rnd(4) != 0) ? w2(1 + rnd(256), 1 + rnd(256)) : 32'(nxt()), rnd(2));
                    3: cyc(1, 8'h14, 32'(nxt()), rnd(2));
                    4: cyc(1, 8'h18, (rnd(3) != 0) ? (32'(rnd(2)) | (32'(rnd(2)) << 1) | (32'(rnd(24)) << 2)) : 32'(nxt()), rnd(2));
                endcase
            end else if (r < (ph == 2 ? 6 : 25) + 12) begin
                logic [31:0] d;
                d = 32'(nxt());
                if (busy_left > 0) d[0] = 1'b0;
                cyc(1, 8'h00, d, rnd(2));
                if (!busy_left && d[0] && !cfg_error) begin end
            end else if (r < 50) cyc(1'b0, 8'(rnd(2) ? 4 : rnd(256)), 32'(nxt()), 1);
            else if (r < 70) begin
                // ghi vao dia chi bat ky ngoai CTRL (dia chi la / STATUS / alias): khong duoc doi trang thai
                logic [7:0] ua;
                ua = 8'(1 + rnd(255));
                if (rnd(4) == 0) ua = 8'(8'h08 + 8'h80 * rnd(2) + rnd(4));
                if (ua == 8'h08 || ua == 8'h0C || ua == 8'h10 || ua == 8'h14 || ua == 8'h18) cyc(0, ua, 32'(nxt()), rnd(2));
                else cyc(1, ua, 32'(nxt()), rnd(2));
            end
            else idle_cyc();
            // FSM gia lap: START hop le o cycle truoc => busy
            if (frame_start === 1'b1 && busy_left == 0) busy_left = 2 + rnd(30);
        end
        repeat (6) @(negedge clk);
        begin
            int miss = 0;
            for (int q = 0; q < 3; q++) for (int r2 = 0; r2 < 2; r2++) if (rctx[q][r2] == 0) miss++;
            $display("TB_SUMMARY seed=%0d cycles=%0d fs=%0d fs_blocked=%0d soft=%0d wr=%0d rd=%0d resets=%0d reset_ctx_missing=%0d done_cyc=%0d err_cyc=%0d checks=%0d h_chk=%0d w_chk=%0d errs=%0d",
                     seed, n_cyc, n_fs, n_fs_blocked, n_soft, n_wr, n_rd, n_rst, miss, n_done, n_errcyc, sva.n_checks, sva.n_h, sva.n_w, sva.errs);
            if (sva.errs != 0) $fatal(1, "TB: SVA co loi");
            if (n_fs == 0 || n_wr == 0) $fatal(1, "TB: vacuous");
            $display("TB_DONE");
        end
        $finish;
    end
endmodule
