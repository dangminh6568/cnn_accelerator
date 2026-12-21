// [Verilator-SVA bench] line_buffer THAT + control_fsm THAT (tap do FSM phat). Tham chieu SV doc lap voi Python.
// Kiem: (1) du lieu moi tap == anh zero-pad ("IDEAL", REQ-SYS-01/LBUF-05/07); (2) window_ready == (pad_top + so_hang_da_nhan >= max_row_needed_ref)
// voi max_row_needed_ref la thanh ghi tre 1 cycle (spec 6.4); (3) buf_rd_valid/giu rd_data; (4) tap dem duoc / thu tu; (5) reset 3 kieu.
// Tham so: +seed=N +nframes=N +k1=1 (them K=1) +k1only=1 (chi K=1; day la test OI-02)
module tb_lbuf;
    logic clk = 1'b0;
    always #5 clk = ~clk;
    logic rst_n = 1'b0, frame_start = 1'b0, valid_in = 1'b0;
    logic [511:0] data_in = '0;
    logic [2:0] cfg_k = 0, cfg_pt = 0, cfg_pl = 0;
    logic [9:0] cfg_h = 0, cfg_w = 0, f_oh = 0, f_ow = 0;
    logic [1:0] cfg_s = 0;
    logic [3:0] f_nci = 0, f_nco = 0;
    logic wd = 0, bd = 0, af = 0;
    wire ready_in, window_ready, bv, busy, done, t_en, fia, lia, b_en;
    wire [9:0] t_oy, t_ox; wire [2:0] t_ky, t_kx, t_cin, t_cout; wire [5:0] b_base;
    logic signed [7:0] rd [7:0];

    control_fsm fsm (.clk(clk), .rst_n(rst_n), .frame_start(frame_start), .cfg_kernel_size(cfg_k), .cfg_num_cin_tiles(f_nci),
                     .cfg_num_cout_tiles(f_nco), .cfg_out_h(f_oh), .cfg_out_w(f_ow), .cfg_skip_en(1'b0), .busy(busy), .done(done),
                     .weight_load_done(wd), .bias_load_done(bd), .skip_load_done(1'b0), .tap_rd_en(t_en), .oy(t_oy), .ox(t_ox), .ky(t_ky),
                     .kx(t_kx), .cin_tile_cnt(t_cin), .cout_tile_cnt(t_cout), .window_ready(window_ready), .bias_rd_en(b_en),
                     .bias_rd_base(b_base), .first_in_acc(fia), .last_in_acc(lia), .ofifo_almost_full(af));
    line_buffer dut (.clk(clk), .rst_n(rst_n), .frame_start(frame_start), .cfg_kernel_size(cfg_k), .cfg_in_height(cfg_h), .cfg_in_width(cfg_w),
                     .cfg_stride(cfg_s), .cfg_pad_top(cfg_pt), .cfg_pad_left(cfg_pl), .valid_in(valid_in), .ready_in(ready_in), .data_in(data_in),
                     .window_ready(window_ready), .rd_en(t_en), .oy(t_oy), .ox(t_ox), .ky(t_ky), .kx(t_kx), .cin_tile_cnt(t_cin),
                     .buf_rd_valid(bv), .rd_data(rd));
    wire [63:0] rdf;
    genvar gi;
    generate for (gi = 0; gi < 8; gi++) begin : g
        assign rdf[8*gi +: 8] = rd[gi];
    end endgenerate

    // ---------------- anh, cau hinh tham chieu
    localparam int MX = 256;
    logic [511:0] img [0:MX-1][0:MX-1];
    int sd, k1, k1only, nframes;
    int cK, cS, cSAME, cH, cW, cNCI, cNCO, cOH, cOW, cPT, cPL;     // cau hinh frame dang chay (tb)
    // cau hinh DA CHOT trong tham chieu (nhu thanh ghi cua DUT)
    int qK = 0, qS = 0, qH = 0, qW = 0, qPT = 0, qPL = 0;
    int accepted = 0, px = 0, mrn_ref = 0;
    logic host_en = 1'b0;
    real host_p = 0.8;
    logic hold = 1'b0, last_acc = 1'b0;

    int errs = 0, nerr_print = 0;
    longint unsigned taps_frame = 0, taps_all = 0, unsafe = 0, mism = 0, mism_sys = 0, frames = 0, n_done = 0, ready_cyc = 0, stall_cyc = 0, pix_acc = 0;
    longint unsigned oy_changes = 0;
    task automatic err(input string s);
        errs++;
        if (nerr_print < 12) begin nerr_print++; $error("%s", s); end
    endtask

    function automatic int out_dim(input int n, K, s, same);
        int c = 0;
        for (int y = 0; y < n; y += s) if (same || (y + K <= n)) c++;
        return c;
    endfunction

    // ---------------- monitor (lay mau truoc canh len)
    logic exp_v = 1'b0;
    logic [63:0] exp_q = '0, prev_rdf = '0;
    logic have_prev = 1'b0;
    logic [9:0] prev_oy = '0;
    int exp_tap_o, exp_tap_x;
    // reset bat dong bo: dua tham chieu ve trang thai reset NGAY
    always @(negedge rst_n) begin
        qK = 0; qS = 0; qH = 0; qW = 0; qPT = 0; qPL = 0; accepted = 0; mrn_ref = 0; exp_v = 1'b0; have_prev = 1'b0;
    end
    always @(posedge clk) if (rst_n) begin : mon
        int wrow_ref, oys, row, col, nmrn, rows_done;
        logic pad;
        wrow_ref = qPT + ((qW > 0) ? accepted / qW : 0);
        // (2) window_ready theo tham chieu
        if (window_ready !== (wrow_ref >= mrn_ref)) err($sformatf("SPEC window_ready=%0b, tham chieu=%0b (wrow=%0d mrn=%0d)", window_ready, (wrow_ref >= mrn_ref), wrow_ref, mrn_ref));
        if (ready_in !== !window_ready) err("REQ-LBUF-03: ready_in != !window_ready");
        if (window_ready) ready_cyc++; else stall_cyc++;
        // (1)+(3) ket qua tap cycle truoc
        if (bv !== exp_v) err($sformatf("REQ-LBUF-06: buf_rd_valid=%0b mong doi %0b", bv, exp_v));
        if (exp_v && rdf !== exp_q) begin
            mism++;
            err($sformatf("IDEAL tap (oy=%0d ox=%0d ky=%0d kx=%0d cin=%0d) DUT=%h dung=%h", exp_tap_o, exp_tap_x, 0, 0, 0, rdf, exp_q));
        end
        if (!exp_v && have_prev && rdf !== prev_rdf) err("REQ-LBUF-06: rd_data doi khi rd_en = 0");
        prev_rdf = rdf; have_prev = 1'b1;
        // tap hien tai
        exp_v = t_en;
        if (t_en) begin
            taps_frame++; taps_all++;
            row = int'(t_oy) * qS + int'(t_ky) - qPT;
            col = int'(t_ox) * qS + int'(t_kx) - qPL;
            pad = (row < 0) || (row >= qH) || (col < 0) || (col >= qW);
            exp_q = pad ? 64'd0 : img[row][col][64*int'(t_cin) +: 64];
            exp_tap_o = t_oy; exp_tap_x = t_ox;
            rows_done = (qW > 0) ? accepted / qW : 0;
            if (!pad && row >= rows_done) unsafe++;
        end
        if (t_oy != prev_oy) oy_changes++;
        prev_oy = t_oy;
        // cap nhat tham chieu cho canh nay (dung gia tri truoc canh)
        oys = int'(t_oy) * ((qS == 2) ? 2 : 1);
        if (oys + qK - 1 - qPT > qH - 1) nmrn = qH + qPT; else nmrn = oys + qK;
        if (frame_start) begin
            qK = cfg_k; qS = cfg_s; qH = cfg_h; qW = cfg_w; qPT = cfg_pt; qPL = cfg_pl; accepted = 0;
        end else if (valid_in && ready_in) begin
            accepted++; px++; pix_acc++; last_acc = 1'b1;
        end
        mrn_ref = nmrn;
        if (done) n_done++;
    end

    // SVA (concurrent). rst_hit: xung reset ngan khong co canh clock
    logic rst_hit = 1'b0;
    always @(negedge rst_n) rst_hit <= 1'b1;
    always @(posedge clk) rst_hit <= 1'b0;
    a_ready: assert property (@(posedge clk) disable iff (!rst_n) ready_in == !window_ready) else $error("SVA a_ready");
    a_bv:    assert property (@(posedge clk) disable iff (!rst_n || rst_hit) bv == $past(t_en)) else $error("SVA a_bv");
    a_hold:  assert property (@(posedge clk) disable iff (!rst_n || rst_hit) !$past(t_en) |-> $stable(rdf)) else $error("SVA a_hold");
    a_nowr:  assert property (@(posedge clk) disable iff (!rst_n || rst_hit) window_ready |-> !(valid_in && ready_in)) else $error("SVA a_nowr");

    // ---------------- host day pixel (lai o canh xuong)
    always @(negedge clk) begin
        if (!host_en || px >= cH * cW) begin
            valid_in <= 1'b0;
        end else begin
            if (valid_in && !last_acc) begin
                // giu valid den khi duoc nhan
            end else begin
                valid_in <= ($urandom_range(0, 9999) < int'(host_p * 10000.0));
            end
            data_in <= img[px / cW][px % cW];
        end
        last_acc = 1'b0;
    end

    task automatic do_reset(input int kind);
        host_en = 1'b0; valid_in = 1'b0; frame_start = 1'b0; wd = 0; bd = 0;
        case (kind)
            0: begin rst_n = 1'b0; #2; @(negedge clk); rst_n = 1'b1; end
            1: begin #7; rst_n = 1'b0; @(negedge clk); rst_n = 1'b1; end
            default: begin #1; rst_n = 1'b0; #2; rst_n = 1'b1; @(negedge clk); end
        endcase
        px = 0;
    endtask

    task automatic run_frame(input int K, S, SAME, H, W, NCI, NCO, input real hp, input int afmode, input int abort_after);
        int oh, ow, tp, tl, ptot, c, wd_at, bd_at, guard;
        int tgt;
        cK = K; cS = S; cSAME = SAME; cH = H; cW = W; cNCI = NCI; cNCO = NCO;
        oh = out_dim(H, K, S, SAME); ow = out_dim(W, K, S, SAME);
        ptot = (SAME != 0) ? (((oh - 1) * S + K - H > 0) ? (oh - 1) * S + K - H : 0) : 0; tp = ptot / 2;
        ptot = (SAME != 0) ? (((ow - 1) * S + K - W > 0) ? (ow - 1) * S + K - W : 0) : 0; tl = ptot / 2;
        cOH = oh; cOW = ow; cPT = tp; cPL = tl;
        for (int r = 0; r < H; r++) for (int cc = 0; cc < W; cc++)
            for (int w = 0; w < 16; w++) img[r][cc][32*w +: 32] = $urandom();
        px = 0; taps_frame = 0; host_p = hp;
        @(negedge clk);
        cfg_k = K; cfg_s = S; cfg_h = H; cfg_w = W; cfg_pt = tp; cfg_pl = tl; f_nci = NCI; f_nco = NCO; f_oh = oh; f_ow = ow;
        frame_start = 1'b1; host_en = 1'b0;
        @(negedge clk);
        frame_start = 1'b0; host_en = 1'b1;
        wd_at = $urandom_range(0, 3); bd_at = wd_at + 1 + $urandom_range(0, 3);
        guard = oh * ow * NCO * K * K * NCI * 40 + H * W * 40 + 3000;
        c = 0; tgt = n_done;
        while (n_done == tgt && c < guard && !(abort_after > 0 && c >= abort_after)) begin
            wd = (c == wd_at); bd = (c == bd_at);
            if (afmode != 0 && $urandom_range(0, 9) == 0) af = ($urandom_range(0, 99) < afmode);
            @(negedge clk);
            c++;
        end
        wd = 0; bd = 0; af = 0;
        if (abort_after > 0) begin host_en = 1'b0; end
        else if (n_done == tgt) err($sformatf("het gioi han: FSM khong xong (K=%0d S=%0d H=%0d W=%0d tap %0d/%0d)", K, S, H, W, taps_frame, oh * ow * NCO * K * K * NCI));
        else begin
            repeat (3) @(negedge clk);
            if (taps_frame != oh * ow * NCO * K * K * NCI) err($sformatf("so tap %0d, mong doi %0d (REQ-FSM-02)", taps_frame, oh * ow * NCO * K * K * NCI));
            if (accepted > H * W) err("nhan nhieu hon H*W pixel (REQ-LBUF-01)");
            if (K == 1 || 1) ;   // (mem check qua hierarchical: REQ-LBUF-02)
            for (int r = ((H > 5) ? H - 5 : 0); r < H; r++) for (int cc = 0; cc < W; cc++)
                if (accepted >= H * W && dut.row_buf[(r % 5) * 256 + cc] !== img[r][cc]) err($sformatf("REQ-LBUF-02 slot sai hang %0d cot %0d", r, cc));
        end
        host_en = 1'b0; valid_in = 1'b0;
        frames++;
        repeat ($urandom_range(2, 6)) @(negedge clk);
    endtask

    function automatic int pickk();
        int r;
        if (k1only != 0) return 1;
        r = $urandom_range(0, (k1 != 0) ? 2 : 1);
        if (k1 != 0) return (r == 0) ? 1 : (r == 1) ? 3 : 5;
        return (r == 0) ? 3 : 5;
    endfunction

    real hps [0:4] = '{1.0, 0.9, 0.5, 0.15, 0.04};
    initial begin
        int K, S, SAME, H, W, hi, rk;
        if (!$value$plusargs("seed=%d", sd)) sd = 1;
        if (!$value$plusargs("nframes=%d", nframes)) nframes = 300;
        if (!$value$plusargs("k1=%d", k1)) k1 = 0;
        if (!$value$plusargs("k1only=%d", k1only)) k1only = 0;
        void'($urandom(sd));
        rst_n = 1'b0;
        repeat (3) @(negedge clk);
        rst_n = 1'b1;
        for (int f = 0; f < nframes; f++) begin
            K = pickk(); S = $urandom_range(1, 2); SAME = $urandom_range(0, 1);
            hi = ((f % 9) == 0) ? 30 : 12;
            H = (SAME != 0) ? $urandom_range(1, hi) : $urandom_range(K, hi);
            W = (SAME != 0) ? $urandom_range(1, hi) : $urandom_range(K, hi);
            if (f == 3 || f == 103) begin
                run_frame(((f == 3) ? 3 : 5), 2, 1 - (f / 100), 9, 256, 1, 1, 1.0, 0, 0);       // W = 256: dia chi 1279
            end else if (f == 7 || f == 107) begin
                run_frame(3, 1 + (f / 100), 1, 256, 2, 2, 1, 1.0, 0, 0);                        // H = 256: written_row = 258
            end else if (f == 11 || f == 12 || f == 13 || f == 14 || f == 111) begin
                // kich thuoc lon: bit 5..7 cua in_height/in_width, ox >= 128 (stride 1)
                if (f == 11)       run_frame(3, 1, 1, 2, 224, 1, 1, 1.0, 0, 0);
                else if (f == 12)  run_frame(3, 1, 1, 100, 3, 1, 1, 1.0, 0, 0);
                else if (f == 14)  run_frame(3, 2, 1, 130, 1, 1, 1, 1.0, 0, 0);
                else if (f == 13)  run_frame((k1 != 0) ? 1 : 3, 1, 0, 3, 130, 1, 1, 1.0, 0, 0);
                else               run_frame(5, 1, 0, 33, 6, 1, 1, 1.0, 0, 0);
            end else if (f % 17 == 5) begin
                // reset bat dong bo giua frame (3 kieu), roi chay frame ke tiep
                run_frame(K, S, SAME, H, W, $urandom_range(1, 8), $urandom_range(1, 2), hps[$urandom_range(0, 4)], 0, $urandom_range(5, 60));
                rk = $urandom_range(0, 2);
                do_reset(rk);
            end else begin
                run_frame(K, S, SAME, H, W, $urandom_range(1, 8), $urandom_range(1, 3), hps[$urandom_range(0, 4)], (f % 3 == 0) ? 60 : 0, 0);
            end
        end
        $display("TB_SUMMARY frames=%0d taps=%0d unsafe_issue=%0d ideal_mism=%0d oy_changes=%0d pixels=%0d ready_cyc=%0d stall_cyc=%0d errs=%0d",
                 frames, taps_all, unsafe, mism, oy_changes, pix_acc, ready_cyc, stall_cyc, errs);
        if (errs == 0) $display("TB_DONE seed=%0d", sd); else $display("TB_FAIL seed=%0d errs=%0d", sd, errs);
        $finish;
    end
endmodule
