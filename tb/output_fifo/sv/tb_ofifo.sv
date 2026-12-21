// Bench Verilator (self-checking) cho output_fifo v4.0. Tham so: +seed=N +ncyc=N
module tb_ofifo;
    logic clk = 1'b0;
    always #5 clk = ~clk;
    logic rst_n, valid_in, ready_out, soft_reset;
    logic signed [7:0] data_in [7:0];
    logic [63:0] din_flat;
    wire valid_out, ofifo_almost_full, ofifo_overflow, ofifo_empty;
    wire signed [63:0] data_out;

    output_fifo dut (.clk(clk), .rst_n(rst_n), .valid_in(valid_in), .data_in(data_in), .valid_out(valid_out), .ready_out(ready_out),
                     .data_out(data_out), .ofifo_almost_full(ofifo_almost_full), .soft_reset(soft_reset),
                     .ofifo_overflow(ofifo_overflow), .ofifo_empty(ofifo_empty));
    ofifo_sva sva (.clk(clk), .rst_n(rst_n), .valid_in(valid_in), .ready_out(ready_out), .soft_reset(soft_reset), .din_flat(din_flat),
                   .valid_out(valid_out), .almost_full(ofifo_almost_full), .overflow(ofifo_overflow), .empty(ofifo_empty),
                   .data_out(data_out), .count_i(dut.count), .wr_ptr_i(dut.wr_ptr), .rd_ptr_i(dut.rd_ptr));
    always_comb for (int j = 0; j < 8; j++) data_in[j] = din_flat[8*j +: 8];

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

    longint unsigned n_cyc = 0, n_wr = 0, n_rd = 0, n_soft = 0, n_rst = 0, n_ovf = 0, n_c16 = 0, n_af = 0, n_wrap = 0;
    longint unsigned rctx [3][3];
    initial for (int p = 0; p < 3; p++) for (int q = 0; q < 3; q++) rctx[p][q] = 0;
    longint unsigned cnt_hist [17];
    initial for (int c = 0; c < 17; c++) cnt_hist[c] = 0;
    always @(posedge clk) begin
        n_cyc++;
        if (rst_n) begin
            cnt_hist[dut.count]++;
            if (valid_in && !soft_reset && dut.count < 16) n_wr++;
            if (valid_out && ready_out && !soft_reset) n_rd++;
            if (valid_in && dut.count == 16 && !soft_reset) n_ovf++;
            if (soft_reset) n_soft++;
            if (dut.count == 16) n_c16++;
            if (ofifo_almost_full) n_af++;
            if (dut.wr_ptr == 15 && valid_in && dut.count < 16) n_wrap++;
        end
    end

    // noi dung bo nho phai bang 0 sau soft_reset va ngay sau reset bat dong bo (REQ-OFIFO-06)
    int mem_errs = 0;
    logic soft_q = 0;
    always @(posedge clk) soft_q <= rst_n && soft_reset;
    always @(negedge clk) if (soft_q) for (int a = 0; a < 16; a++) if (dut.fifo_mem[a] !== 64'd0) begin mem_errs++; $error("SVA-O6: soft_reset khong xoa noi dung o %0d", a); end
    always @(negedge rst_n) begin #1; for (int a = 0; a < 16; a++) if (dut.fifo_mem[a] !== 64'd0) begin mem_errs++; $error("SVA-O6: reset khong xoa noi dung o %0d", a); end end

    longint unsigned seed, ncyc;
    int pw, pr, ps, kind, hold_r;

    task automatic cyc();
        valid_in = (rnd(100) < pw);
        din_flat = nxt();
        if (rnd(8) == 0) din_flat = '1;
        if (rnd(8) == 0) din_flat = 64'h8080808080808080;
        if (rnd(8) == 0) din_flat = 64'h7F7F7F7F7F7F7F7F;
        if (hold_r > 0) begin ready_out = 0; hold_r--; end
        else ready_out = (rnd(100) < pr);
        soft_reset = (rnd(1000) < ps);
        @(negedge clk);
    endtask

    task automatic do_reset(input int k);
        int cc;
        n_rst++;
        cc = (dut.count == 0) ? 0 : (dut.count == 16 ? 2 : 1);
        rctx[k][cc]++;
        if (k == 0) begin rst_n = 0; @(negedge clk); rst_n = 1; end
        else if (k == 1) begin #7; rst_n = 0; #2; rst_n = 1; end
        else begin rst_n = 0; repeat (2) @(negedge clk); rst_n = 1; end
    endtask

    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("ncyc=%d", ncyc)) ncyc = 100000;
        rs = 64'h9E3779B97F4A7C15 ^ (seed * 64'hD1B54A32D192ED03);
        for (int i = 0; i < 8; i++) void'(nxt());
        rst_n = 0; valid_in = 0; ready_out = 0; soft_reset = 0; din_flat = 0; hold_r = 0; pw = 50; pr = 50; ps = 3;
        @(negedge clk); @(negedge clk);
        rst_n = 1;
        @(negedge clk);
        for (longint unsigned it = 0; it < ncyc; it++) begin
            if (it % 2500 == 0) begin
                kind = rnd(8);
                case (kind)
                    0: begin pw = 90; pr = 20; end
                    1: begin pw = 50; pr = 50; end
                    2: begin pw = 20; pr = 90; end
                    3: begin pw = 95; pr = 95; end
                    4: begin pw = 70; pr = 30; end
                    5: begin pw = 50; pr = 5;  end
                    6: begin pw = 100; pr = 0; end
                    default: begin pw = 100 - rnd(100); pr = rnd(101); end
                endcase
                ps = rnd(3) == 0 ? 0 : 1 + rnd(8);
            end
            if (rnd(600) == 0) hold_r = 20 + rnd(60);
            if (rnd(400) == 0) do_reset(rnd(3));
            else cyc();
        end
        repeat (4) @(negedge clk);
        begin
            int miss = 0;
            for (int q = 0; q < 3; q++) for (int r = 0; r < 3; r++) if (rctx[q][r] == 0) miss++;
            $display("TB_SUMMARY seed=%0d cycles=%0d wr=%0d rd=%0d rej=%0d soft=%0d resets=%0d reset_ctx_missing=%0d full_cyc=%0d af_cyc=%0d wr_wrap=%0d both=%0d checks=%0d errs=%0d",
                     seed, n_cyc, n_wr, n_rd, n_ovf, n_soft, n_rst, miss, n_c16, n_af, n_wrap, sva.n_both, sva.n_checks, sva.errs);
            if (sva.errs != 0 || mem_errs != 0) $fatal(1, "TB: SVA co loi");
            if (n_wr == 0 || n_rd == 0 || n_ovf == 0 || n_c16 == 0) $fatal(1, "TB: vacuous");
            $display("TB_DONE");
        end
        $finish;
    end
endmodule
