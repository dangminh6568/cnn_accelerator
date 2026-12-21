// Bench Verilator (self-checking) cho bias_mem v4.0. Tham so: +seed=N +ncyc=N
module tb_bias;
    logic clk = 1'b0;
    always #5 clk = ~clk;

    logic rst_n;
    logic frame_start, valid_in, last_in, rd_en;
    logic signed [31:0] data_in;
    logic [5:0] rd_base;
    logic ready_in, load_done, rd_valid;
    logic signed [31:0] rd_bias [7:0];

    bias_mem dut (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .valid_in(valid_in), .ready_in(ready_in), .data_in(data_in), .last_in(last_in),
        .load_done(load_done), .rd_en(rd_en), .rd_base(rd_base),
        .rd_valid(rd_valid), .rd_bias(rd_bias)
    );

    bias_sva sva (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start), .valid_in(valid_in), .ready_in(ready_in),
        .data_in(data_in), .last_in(last_in), .load_done(load_done), .rd_en(rd_en), .rd_base(rd_base),
        .rd_valid(rd_valid), .rd_bias(rd_bias),
        .wr_ptr_i(dut.wr_ptr), .mem_i(dut.bias_reg)
    );

    // ---------------------------------------------------------------- ngau nhien
    logic [63:0] rs;
    function automatic logic [63:0] nxt();
        rs = rs ^ (rs << 13);
        rs = rs ^ (rs >> 7);
        rs = rs ^ (rs << 17);
        return rs;
    endfunction

    function automatic int rnd(input int n);     // 0 .. n-1
        logic [63:0] r;
        r = nxt();
        return int'(r % 64'(n));
    endfunction

    function automatic logic signed [31:0] dclass();
        int k;
        k = rnd(8);
        case (k)
            0: return 32'sh80000000;
            1: return -32'sd1;
            2: return 32'sd0;
            3: return 32'sd1;
            4: return 32'sh7FFFFFFF;
            5: return 32'(nxt());
            6: return 32'(rnd(2001) - 1000);
            default: return 32'(nxt());
        endcase
    endfunction

    // ---------------------------------------------------------------- thong ke
    longint unsigned n_cyc = 0, n_wr = 0, n_rd = 0, n_rst = 0, n_ld = 0, n_fs = 0;
    longint unsigned rctx [2][2][2];     // [phase][ptr_mid][rd_busy]
    initial for (int p = 0; p < 2; p++) for (int q = 0; q < 2; q++) for (int r = 0; r < 2; r++) rctx[p][q][r] = 0;
    bit [63:0] rd_addr_seen = 0;

    always @(posedge clk) begin
        n_cyc++;
        if (rst_n && valid_in) n_wr++;
        if (rst_n && rd_en) begin
            n_rd++;
            for (int i = 0; i < 8; i++) if (int'(rd_base) + i < 64) rd_addr_seen[int'(rd_base) + i] = 1'b1;
        end
        if (load_done && rst_n) n_ld++;
        if (rst_n && frame_start) n_fs++;
    end

    // ---------------------------------------------------------------- chinh
    longint unsigned seed, ncyc;
    int rst_hold;
    int cnt;                   // so word da nap ke tu last_in / frame_start / reset (de giu hop dong <= 64 word)
    int act, kk, kind;
    int pw, pr, pf;            // phan tram
    logic [63:0] rr;
    logic blk_ptr_mid, blk_rd_busy;

    logic [63:0] tmp64;
    task automatic drive_idle();
        valid_in = 1'b0; rd_en = 1'b0; frame_start = 1'b0;
        tmp64 = nxt(); data_in = 32'(tmp64); last_in = tmp64[40]; rd_base = 6'(tmp64 >> 8);
    endtask

    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("ncyc=%d", ncyc)) ncyc = 200000;
        rs = 64'h9E3779B97F4A7C15 ^ (seed * 64'hD1B54A32D192ED03);
        if (rs == 0) rs = 64'h1;
        rst_n = 1'b0; cnt = 0; rst_hold = 0; pw = 50; pr = 30; pf = 1;
        drive_idle();
        repeat (3) @(negedge clk);
        rst_n = 1'b1;

        for (longint unsigned c = 0; c < ncyc; c++) begin
            @(negedge clk);
            if (c % 300 == 0) begin
                kk = rnd(4); pw = (kk == 0) ? 0 : (kk == 1) ? 20 : (kk == 2) ? 60 : 95;
                kk = rnd(4); pr = (kk == 0) ? 0 : (kk == 1) ? 30 : (kk == 2) ? 70 : 100;
                kk = rnd(3); pf = (kk == 0) ? 0 : (kk == 1) ? 1 : 10;
            end
            if (rst_hold > 0) begin
                rst_hold--;
                drive_idle();
                if (rst_hold == 0) rst_n = 1'b1;
            end else begin
                // chon hanh dong trong hop dong: khong ghi cung cycle voi doc / frame_start
                drive_idle();
                act = rnd(100);
                if (act < pw) begin
                    valid_in = 1'b1;
                    data_in  = dclass();
                    if (cnt == 63) last_in = 1'b1;
                    else           last_in = (rnd(100) < 8);
                    cnt = last_in ? 0 : cnt + 1;
                end else if (rnd(100) < pr) begin
                    rd_en = 1'b1;
                    rd_base = (rnd(100) < 85) ? 6'(8 * rnd(8)) : 6'(rnd(57));
                    if (rnd(100) < pf) begin frame_start = 1'b1; cnt = 0; end
                end else if (rnd(100) < pf) begin
                    frame_start = 1'b1; cnt = 0;
                end
                // reset bat dong bo, hai kieu
                if (rnd(400) == 0) begin
                    kind = rnd(2);
                    blk_ptr_mid = (dut.wr_ptr != 0);
                    blk_rd_busy = rd_valid;
                    rst_hold = 1 + rnd(3);
                    n_rst++;
                    cnt = 0;
                    if (kind == 0) begin
                        rctx[0][blk_ptr_mid][blk_rd_busy]++;
                        valid_in = 1'b0;            // khong nap trong luc reset
                        rst_n = 1'b0;
                    end else begin
                        #7;                          // sau canh len cua cycle nay
                        blk_ptr_mid = (dut.wr_ptr != 0);
                        blk_rd_busy = rd_valid;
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
            $display("TB_SUMMARY seed=%0d cycles=%0d writes=%0d reads=%0d loads_done=%0d fs=%0d resets=%0d reset_ctx_missing=%0d checks=%0d soft_hold_viol=%0d soft_rst0_viol=%0d",
                     seed, n_cyc, n_wr, n_rd, n_ld, n_fs, n_rst, miss, sva.n_checks, sva.n_soft_hold, sva.n_soft_rst0);
            if (n_rd == 0 || n_wr == 0) $fatal(1, "TB: khong co doc/ghi nao (vacuous)");
            $display("TB_DONE");
        end
        $finish;
    end
endmodule
