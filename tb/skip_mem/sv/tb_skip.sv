// Bench Verilator (self-checking) cho skip_mem v4.0. Tham so: +seed=N +ncyc=N
module tb_skip;
    logic clk = 1'b0;
    always #5 clk = ~clk;

    logic rst_n, frame_start, valid_in, last_in, rd_en;
    logic [63:0] data_in;
    logic ready_in, load_done, rd_valid;
    logic signed [7:0] rd_skip [7:0];

    skip_mem dut (.clk(clk), .rst_n(rst_n), .frame_start(frame_start), .valid_in(valid_in), .ready_in(ready_in),
                  .data_in(data_in), .last_in(last_in), .load_done(load_done), .rd_en(rd_en), .rd_valid(rd_valid), .rd_skip(rd_skip));

    skip_sva sva (.clk(clk), .rst_n(rst_n), .frame_start(frame_start), .valid_in(valid_in), .ready_in(ready_in),
                  .data_in(data_in), .last_in(last_in), .load_done(load_done), .rd_en(rd_en), .rd_valid(rd_valid), .rd_skip(rd_skip),
                  .wr_ptr_i(dut.wr_ptr), .rd_ptr_i(dut.rd_ptr), .mem_i(dut.mem));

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
    logic [63:0] wtmp;
    function automatic logic [63:0] rword();
        int k;
        k = rnd(10);
        wtmp = nxt();
        if (k == 0) wtmp = '0;
        else if (k == 1) wtmp = '1;
        else if (k == 2) wtmp = 64'(1) << rnd(64);
        else if (k == 3) wtmp = ~(64'(1) << rnd(64));
        return wtmp;
    endfunction

    longint unsigned n_cyc = 0, n_wr = 0, n_rd = 0, n_rst = 0, n_ld = 0, n_fs = 0, n_w2047 = 0, n_r2047 = 0, n_rwrap = 0;
    longint unsigned rctx [2][2][2];     // [phase][ptr_mid][rd_busy]
    int cur_rp = 0;
    initial for (int p = 0; p < 2; p++) for (int q = 0; q < 2; q++) for (int r = 0; r < 2; r++) rctx[p][q][r] = 0;
    always @(posedge clk) begin
        n_cyc++;
        if (rst_n && valid_in) begin n_wr++; if (dut.wr_ptr == 2047) n_w2047++; end
        if (rst_n && rd_en) begin n_rd++; if (dut.rd_ptr == 2047) n_r2047++; if (dut.rd_ptr == 0 && n_rd > 2048) n_rwrap++; end
        if (load_done && rst_n) n_ld++;
        if (rst_n && frame_start) n_fs++;
    end

    longint unsigned seed, ncyc;
    int qleft = 0; int rst_hold, cnt, act, kk, kind, pw, pr, pf, pl;
    logic blk_ptr_mid, blk_rd_busy;
    logic [63:0] tmp64;

    task automatic drive_idle();
        valid_in = 1'b0; rd_en = 1'b0; frame_start = 1'b0;
        data_in = rword(); tmp64 = nxt();
        last_in = tmp64[40];
    endtask

    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("ncyc=%d", ncyc)) ncyc = 100000;
        rs = 64'h9E3779B97F4A7C15 ^ (seed * 64'hD1B54A32D192ED03);
        if (rs == 0) rs = 64'h1;
        rst_n = 1'b0; cnt = 0; rst_hold = 0; pw = 50; pr = 30; pf = 1; pl = 4;
        drive_idle();
        repeat (3) @(negedge clk);
        rst_n = 1'b1;
        for (longint unsigned c = 0; c < ncyc; c++) begin
            @(negedge clk);
            if (c % 300 == 0) begin
                if (qleft > 0) qleft--; else if (rnd(4) == 0) qleft = 9;
                kk = rnd(4); pw = (kk == 0) ? 0 : (kk == 1) ? 20 : (kk == 2) ? 60 : 95;
                kk = rnd(4); pr = (kk == 0) ? 0 : (kk == 1) ? 30 : (kk == 2) ? 70 : 100;
                kk = rnd(3); pf = (kk == 0) ? 0 : (kk == 1) ? 1 : 10;
                if (!(pl == 0 && cnt > 0)) begin kk = rnd(4); pl = (kk == 0) ? 0 : (kk == 1) ? 1 : (kk == 2) ? 4 : 30; end
                if (qleft > 0 && !(pl == 0 && cnt > 0)) begin pw = 0; pr = 100; pf = 0; end
                if (pl == 0 && cnt > 0) pw = 95;
            end
            if (rst_hold > 0) begin
                rst_hold--;
                drive_idle();
                if (rst_hold == 0) rst_n = 1'b1;
            end else begin
                drive_idle();
                act = rnd(100);
                if (act < pw) begin
                    valid_in = 1'b1; data_in = rword();
                    if (cnt == 2047) begin last_in = 1'b1; pl = 4; end
                    else             last_in = (rnd(1000) < pl);
                    cnt = last_in ? 0 : cnt + 1;
                end else if (rnd(100) < pr) begin
                    rd_en = 1'b1;
                end else if (rnd(100) < pf && pl != 0) begin
                    frame_start = 1'b1; cnt = 0;
                end
                if (qleft == 0 && rnd(400) == 0 && !(pl == 0 && cnt > 0)) begin
                    kind = rnd(2);
                    rst_hold = 1 + rnd(3);
                    n_rst++;
                    cnt = 0;
                    if (kind == 0) begin
                        blk_ptr_mid = (dut.wr_ptr != 0); blk_rd_busy = rd_valid;
                        rctx[0][blk_ptr_mid][blk_rd_busy]++;
                        valid_in = 1'b0;
                        rst_n = 1'b0;
                    end else begin
                        #7;
                        blk_ptr_mid = (dut.wr_ptr != 0); blk_rd_busy = rd_valid;
                        rctx[1][blk_ptr_mid][blk_rd_busy]++;
                        rst_n = 1'b0;
                    end
                end
            end
        end
        repeat (6) @(negedge clk);
        begin
            int miss = 0;
            for (int p = 0; p < 2; p++) for (int q = 0; q < 2; q++) for (int r = 0; r < 2; r++) if (rctx[p][q][r] == 0) miss++;
            $display("TB_SUMMARY seed=%0d cycles=%0d writes=%0d reads=%0d loads_done=%0d fs=%0d resets=%0d reset_ctx_missing=%0d w2047=%0d r2047=%0d rwrap=%0d checks=%0d sweeps=%0d soft_hold_viol=%0d soft_rst0_viol=%0d",
                     seed, n_cyc, n_wr, n_rd, n_ld, n_fs, n_rst, miss, n_w2047, n_r2047, n_rwrap, sva.n_checks, sva.n_sweeps,
                     sva.n_soft_hold, sva.n_soft_rst0);
            if (n_rd == 0 || n_wr == 0) $fatal(1, "TB: khong co doc/ghi nao (vacuous)");
            $display("TB_DONE");
        end
        $finish;
    end
endmodule
