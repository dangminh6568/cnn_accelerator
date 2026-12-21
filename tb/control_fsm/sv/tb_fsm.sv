// Bench Verilator (self-checking) cho control_fsm v4.0. Tham so: +seed=N +ncyc=N
module tb_fsm;
    logic clk = 1'b0;
    always #5 clk = ~clk;

    logic rst_n, fs, wld, bld, sld, wr, af;
    logic [2:0] K_i; logic [3:0] ncin_i, ncout_i; logic [9:0] oh_i, ow_i; logic skip_i;
    logic busy, done, tap, bias_en, first, last;
    logic [9:0] oy, ox; logic [2:0] ky, kx, cin, cout; logic [5:0] bias_base;

    control_fsm dut (.clk(clk), .rst_n(rst_n), .frame_start(fs), .cfg_kernel_size(K_i), .cfg_num_cin_tiles(ncin_i),
        .cfg_num_cout_tiles(ncout_i), .cfg_out_h(oh_i), .cfg_out_w(ow_i), .cfg_skip_en(skip_i), .busy(busy), .done(done),
        .weight_load_done(wld), .bias_load_done(bld), .skip_load_done(sld), .tap_rd_en(tap), .oy(oy), .ox(ox), .ky(ky), .kx(kx),
        .cin_tile_cnt(cin), .cout_tile_cnt(cout), .window_ready(wr), .bias_rd_en(bias_en), .bias_rd_base(bias_base),
        .first_in_acc(first), .last_in_acc(last), .ofifo_almost_full(af));

    fsm_sva sva (.clk(clk), .rst_n(rst_n), .frame_start(fs), .K_i(K_i), .ncin_i(ncin_i), .ncout_i(ncout_i), .oh_i(oh_i), .ow_i(ow_i),
        .skip_i(skip_i), .wld(wld), .bld(bld), .sld(sld), .wr(wr), .af(af), .busy(busy), .done(done), .tap(tap), .oy(oy), .ox(ox),
        .ky(ky), .kx(kx), .cin(cin), .cout(cout), .bias_en(bias_en), .bias_base(bias_base), .first(first), .last(last),
        .fsm_i(3'(dut.fsm_q)), .oy_i(dut.oy_cnt_q), .ox_i(dut.ox_cnt_q), .cout_i(dut.cout_tile_cnt_q), .ky_i(dut.ky_cnt_q),
        .kx_i(dut.kx_cnt_q), .cin_i(dut.cin_tile_cnt_q));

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

    // cau hinh that cua layer dang chay (DUT chi nhin thay no khi khong phai S_IDLE/S_DONE hoac khi co frame_start)
    int rK, rn, rm, roh, row, rskip;
    int dw, db, ds, pre, pw, pa, bw, ba, cw, ca;
    bit go, need_plan;
    int age, prev_st, rst_hold, kk, kind, nt;
    longint unsigned seed, ncyc;
    longint unsigned n_layers = 0, n_rst = 0, n_fsx = 0;
    longint unsigned kn [6][9];
    longint unsigned km [6][9];
    longint unsigned rctx [7][2];
    longint unsigned dbin [4];
    initial begin
        for (int p = 0; p < 6; p++) for (int q = 0; q < 9; q++) begin kn[p][q] = 0; km[p][q] = 0; end
        for (int p = 0; p < 7; p++) for (int q = 0; q < 2; q++) rctx[p][q] = 0;
        for (int p = 0; p < 4; p++) dbin[p] = 0;
    end

    task automatic plan_layer();
        kk = rnd(3); rK = (kk == 0) ? 1 : (kk == 1) ? 3 : 5;
        rn = 1 + rnd(8); rm = 1 + rnd(8);
        kk = rnd(20);
        if (kk == 0)      begin rK = 1; rn = 1; rm = 1; roh = 1 + rnd(3); row = (rnd(3) == 0) ? 256 : 1 + rnd(256); end
        else if (kk == 1) begin rK = 1; rn = 1; rm = 1; roh = (rnd(3) == 0) ? 256 : 1 + rnd(256); row = 1 + rnd(2); end
        else begin
            nt = 1 + rnd((kk < 4) ? 1500 : 300);
            roh = 1 + rnd(4); row = 1 + rnd(6);
            while (roh * row * rK * rK * rn * rm > nt && (roh > 1 || row > 1)) begin
                if (row > 1) row--; else roh--;
            end
        end
        rskip = rnd(2);
        kk = rnd(5); dw = (kk < 2) ? 1 : (kk == 2) ? 2 : (kk == 3) ? 5 : 20;
        kk = rnd(4); db = (kk < 2) ? 1 : (kk == 2) ? 3 : 12;
        kk = rnd(3); ds = (kk == 0) ? 1 : (kk == 1) ? 2 : 7;
        kk = rnd(4); pre = (kk < 2) ? 0 : (kk == 2) ? 1 : 4;
        kk = rnd(4); pw = (kk == 0) ? 0 : (kk == 1) ? 5 : (kk == 2) ? 30 : 70;
        kk = rnd(4); pa = (kk == 0) ? 0 : (kk == 1) ? 5 : (kk == 2) ? 30 : 70;
        bw = rnd(8); ba = rnd(8); cw = 0; ca = 0;
        go = 1;
        n_layers++;
    endtask

    task automatic drive_cfg(input bit real_cfg);
        if (real_cfg) begin
            K_i = 3'(rK); ncin_i = 4'(rn); ncout_i = 4'(rm); oh_i = 10'(roh); ow_i = 10'(row); skip_i = 1'(rskip);
        end else begin
            K_i = 3'(nxt()); ncin_i = 4'(nxt()); ncout_i = 4'(nxt()); oh_i = 10'(nxt()); ow_i = 10'(nxt()); skip_i = 1'(nxt());
        end
    endtask

    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("ncyc=%d", ncyc)) ncyc = 100000;
        rs = 64'h9E3779B97F4A7C15 ^ (seed * 64'hD1B54A32D192ED03);
        if (rs == 0) rs = 64'h1;
        rst_n = 1'b0; fs = 0; wld = 0; bld = 0; sld = 0; wr = 1; af = 0;
        rK = 1; rn = 1; rm = 1; roh = 1; row = 1; rskip = 0; go = 0; need_plan = 1; age = 0; prev_st = 0; rst_hold = 0;
        pw = 0; pa = 0; bw = 0; ba = 0; cw = 0; ca = 0; dw = 1; db = 1; ds = 1; pre = 0;
        drive_cfg(1);
        repeat (3) @(negedge clk);
        rst_n = 1'b1;
        for (longint unsigned c = 0; c < ncyc; c++) begin
            @(negedge clk);
            if (sva.st != prev_st) begin age = 0; prev_st = sva.st; end else age++;
            if (sva.st != 0) need_plan = 1;
            fs = 0; wld = 0; bld = 0; sld = 0; wr = 1; af = 0;
            if (rst_hold > 0) begin
                rst_hold--;
                if (rst_hold == 0) rst_n = 1'b1;
                wr = rnd(2); af = rnd(2);
                drive_cfg(0);
            end else begin
                if (sva.st == 0 && need_plan) begin plan_layer(); need_plan = 0; end
                case (sva.st)
                    0: if (go && age >= pre) begin fs = 1; go = 0; kn[(rK+1)/2][rn]++; km[(rK+1)/2][rm]++; n_fsx++; end
                    1: begin wr = rnd(2); af = rnd(2); if (age >= dw - 1) begin wld = 1; dbin[(dw == 1) ? 0 : (dw <= 5) ? 1 : 2]++; end end
                    2: begin wr = rnd(2); af = rnd(2); if (age >= db - 1) bld = 1; end
                    6: begin wr = rnd(2); af = rnd(2); if (age >= ds - 1) sld = 1; end
                    3: begin
                        if (cw > 0) begin cw--; wr = 0; end
                        else if (rnd(100) < pw) begin wr = 0; cw = rnd(bw + 1); end
                        if (ca > 0) begin ca--; af = 1; end
                        else if (rnd(100) < pa) begin af = 1; ca = rnd(ba + 1); end
                    end
                    default: begin wr = rnd(2); af = rnd(2); end
                endcase
                if (!rskip && sva.st != 6) sld = (rnd(4) == 0);          // skip_load_done tuy y khi skip_en = 0 (REQ-FSM-09)
                drive_cfg(!((sva.st == 0 || sva.st == 5) && !fs));
                // reset bat dong bo, hai kieu
                if (rnd(1500) == 0) begin
                    kind = rnd(2);
                    rst_hold = 1 + rnd(3);
                    n_rst++;
                    need_plan = 1; go = 0;
                    if (kind == 0) begin
                        rctx[sva.st][0]++;
                        fs = 0;
                        rst_n = 1'b0;
                    end else begin
                        #7;
                        rctx[sva.st][1]++;
                        rst_n = 1'b0;
                    end
                end
            end
        end
        repeat (6) @(negedge clk);
        begin
            int kmiss = 0, mmiss = 0, rmiss = 0;
            for (int p = 1; p <= 3; p++) for (int q = 1; q <= 8; q++) begin if (kn[p][q] == 0) kmiss++; if (km[p][q] == 0) mmiss++; end
            for (int p = 0; p < 7; p++) for (int q = 0; q < 2; q++) if (rctx[p][q] == 0) rmiss++;
            $display("TB_SUMMARY seed=%0d cycles=%0d layers=%0d fs=%0d taps=%0d stalls=%0d dones=%0d resets=%0d kn_missing=%0d km_missing=%0d reset_ctx_missing=%0d checks=%0d",
                     seed, ncyc, n_layers, n_fsx, sva.n_tap, sva.n_stall, sva.n_done, n_rst, kmiss, mmiss, rmiss, sva.n_checks);
            if (sva.n_tap == 0 || sva.n_done == 0) $fatal(1, "TB: khong co tap/done nao (vacuous)");
            $display("TB_DONE");
        end
        $finish;
    end
endmodule
