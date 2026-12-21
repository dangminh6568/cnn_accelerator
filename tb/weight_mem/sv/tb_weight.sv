// Bench Verilator (self-checking) cho weight_mem v4.0. Tham so: +seed=N +ncyc=N
module tb_weight;
    logic clk = 1'b0;
    always #5 clk = ~clk;

    logic rst_n;
    logic frame_start, valid_in, last_in, rd_en;
    logic [2:0] cfg_k;
    logic [3:0] cfg_n;
    logic [511:0] data_in;
    logic [2:0] ct, ky, kx, cit;
    logic ready_in, load_done, rd_valid;
    logic signed [7:0] rd_weight [7:0][7:0];

    weight_mem dut (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start),
        .cfg_kernel_size(cfg_k), .cfg_num_cin_tiles(cfg_n),
        .valid_in(valid_in), .ready_in(ready_in), .data_in(data_in), .last_in(last_in), .load_done(load_done),
        .rd_en(rd_en), .cout_tile_cnt(ct), .ky(ky), .kx(kx), .cin_tile_cnt(cit),
        .rd_valid(rd_valid), .rd_weight(rd_weight)
    );

    weight_sva sva (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start), .cfg_kernel_size(cfg_k), .cfg_num_cin_tiles(cfg_n),
        .valid_in(valid_in), .ready_in(ready_in), .data_in(data_in), .last_in(last_in), .load_done(load_done),
        .rd_en(rd_en), .cout_tile_cnt(ct), .ky(ky), .kx(kx), .cin_tile_cnt(cit),
        .rd_valid(rd_valid), .rd_weight(rd_weight),
        .wr_ptr_i(dut.wr_ptr), .kernel_i(dut.kernel_size), .ncin_i(dut.num_cin_tiles), .rd_addr_i(dut.rd_addr),
        .mem_i(dut.mem)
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

    logic [511:0] wtmp;
    function automatic logic [511:0] rword();
        int k;
        k = rnd(10);
        for (int q = 0; q < 8; q++) wtmp[q*64 +: 64] = nxt();
        if (k == 0) wtmp = '0;
        else if (k == 1) wtmp = '1;
        else if (k == 2) wtmp = 512'(1) << rnd(512);
        else if (k == 3) wtmp = ~(512'(1) << rnd(512));
        return wtmp;
    endfunction

    // ---------------------------------------------------------------- thong ke
    longint unsigned n_cyc = 0, n_wr = 0, n_rd = 0, n_rst = 0, n_ld = 0, n_fs = 0, n_a0 = 0, n_a1599 = 0, n_fsrd = 0;
    longint unsigned rctx [2][2][2];     // [phase][ptr_mid][rd_busy]
    longint unsigned kn [6][9];          // [K][ncin] cac lan doc
    initial begin
        for (int p = 0; p < 2; p++) for (int q = 0; q < 2; q++) for (int r = 0; r < 2; r++) rctx[p][q][r] = 0;
        for (int p = 0; p < 6; p++) for (int q = 0; q < 9; q++) kn[p][q] = 0;
    end

    int curK, curN;
    bit cfg_valid;
    always @(posedge clk) begin
        n_cyc++;
        if (rst_n && valid_in) n_wr++;
        if (rst_n && rd_en) begin
            n_rd++;
            kn[curK][curN]++;
            if (((int'(ct) * curK + int'(ky)) * curK + int'(kx)) * curN + int'(cit) == 0) n_a0++;
            if (((int'(ct) * curK + int'(ky)) * curK + int'(kx)) * curN + int'(cit) == 1599) n_a1599++;
            if (frame_start) n_fsrd++;
        end
        if (load_done && rst_n) n_ld++;
        if (rst_n && frame_start) n_fs++;
    end

    // ---------------------------------------------------------------- chinh
    longint unsigned seed, ncyc;
    int rst_hold;
    int cnt;
    int act, kk, kind;
    int pw, pr, pf, pl;
    logic blk_ptr_mid, blk_rd_busy;
    logic [63:0] tmp64;

    task automatic drive_idle();
        valid_in = 1'b0; rd_en = 1'b0; frame_start = 1'b0;
        data_in = rword(); tmp64 = nxt();
        last_in = tmp64[40];
        ct = 3'(tmp64 >> 8); ky = 3'(tmp64 >> 12); kx = 3'(tmp64 >> 16); cit = 3'(tmp64 >> 20);
        cfg_k = 3'(tmp64 >> 24); cfg_n = 4'(tmp64 >> 28);
    endtask

    task automatic pick_tap();
        kk = rnd(10);
        if (kk == 0)      begin ct = 3'd7; ky = 3'(curK - 1); kx = 3'(curK - 1); cit = 3'(curN - 1); end   // tap xa nhat
        else if (kk == 1) begin ct = 3'd0; ky = 3'd0; kx = 3'd0; cit = 3'd0; end
        else              begin ct = 3'(rnd(8)); ky = 3'(rnd(curK)); kx = 3'(rnd(curK)); cit = 3'(rnd(curN)); end
    endtask

    task automatic new_layer();
        kk = rnd(3);
        curK = (kk == 0) ? 1 : (kk == 1) ? 3 : 5;
        curN = 1 + rnd(8);
        cfg_k = 3'(curK); cfg_n = 4'(curN);
        frame_start = 1'b1; cnt = 0; cfg_valid = 1'b1;
    endtask

    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("ncyc=%d", ncyc)) ncyc = 100000;
        rs = 64'h9E3779B97F4A7C15 ^ (seed * 64'hD1B54A32D192ED03);
        if (rs == 0) rs = 64'h1;
        rst_n = 1'b0; cnt = 0; rst_hold = 0; pw = 50; pr = 30; pf = 1; pl = 4; curK = 1; curN = 1; cfg_valid = 1'b0;
        drive_idle();
        repeat (3) @(negedge clk);
        rst_n = 1'b1;

        for (longint unsigned c = 0; c < ncyc; c++) begin
            @(negedge clk);
            if (c % 300 == 0) begin
                kk = rnd(4); pw = (kk == 0) ? 0 : (kk == 1) ? 20 : (kk == 2) ? 60 : 95;
                kk = rnd(4); pr = (kk == 0) ? 0 : (kk == 1) ? 30 : (kk == 2) ? 70 : 100;
                kk = rnd(3); pf = (kk == 0) ? 0 : (kk == 1) ? 1 : 10;
                if (!(pl == 0 && cnt > 0)) begin kk = rnd(4); pl = (kk == 0) ? 0 : (kk == 1) ? 1 : (kk == 2) ? 4 : 30; end
                if (pl == 0 && cnt > 0) pw = 95;                // dang nap dai: giu den khi xong   // xac suat last_in moi nghin word; 0 => chi last o word 1600
            end
            if (rst_hold > 0) begin
                rst_hold--;
                drive_idle();
                if (rst_hold == 0) rst_n = 1'b1;
            end else begin
                drive_idle();
                act = rnd(100);
                if (act < pw) begin
                    valid_in = 1'b1;
                    data_in  = rword();
                    if (cnt == 1599) begin last_in = 1'b1; pl = 4; end
                    else             last_in = (rnd(1000) < pl);
                    cnt = last_in ? 0 : cnt + 1;
                end else if (cfg_valid && rnd(100) < pr) begin
                    rd_en = 1'b1;
                    pick_tap();
                    if (rnd(100) < pf && pl != 0) begin new_layer(); end          // frame_start cung cycle doc: doc dung cau hinh CU
                end else if (rnd(100) < pf && pl != 0) begin
                    new_layer();
                end
                // reset bat dong bo, hai kieu
                if (rnd(400) == 0 && !(pl == 0 && cnt > 0)) begin
                    kind = rnd(2);
                    blk_ptr_mid = (dut.wr_ptr != 0);
                    blk_rd_busy = rd_valid;
                    rst_hold = 1 + rnd(3);
                    n_rst++;
                    cnt = 0;
                    cfg_valid = 1'b0;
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
            int miss = 0, kmiss = 0;
            for (int p = 0; p < 2; p++) for (int q = 0; q < 2; q++) for (int r = 0; r < 2; r++) if (rctx[p][q][r] == 0) miss++;
            for (int p = 1; p <= 5; p += 2) for (int q = 1; q <= 8; q++) if (kn[p][q] == 0) kmiss++;
            $display("TB_SUMMARY seed=%0d cycles=%0d writes=%0d reads=%0d loads_done=%0d fs=%0d fs_rd=%0d resets=%0d reset_ctx_missing=%0d kn_missing=%0d a0=%0d a1599=%0d checks=%0d sweeps=%0d soft_hold_viol=%0d soft_rst0_viol=%0d",
                     seed, n_cyc, n_wr, n_rd, n_ld, n_fs, n_fsrd, n_rst, miss, kmiss, n_a0, n_a1599, sva.n_checks, sva.n_sweeps,
                     sva.n_soft_hold, sva.n_soft_rst0);
            if (n_rd == 0 || n_wr == 0) $fatal(1, "TB: khong co doc/ghi nao (vacuous)");
            $display("TB_DONE");
        end
        $finish;
    end
endmodule
