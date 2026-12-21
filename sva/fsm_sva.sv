// Checker cho control_fsm v4.0 (Verilator, 2 trang thai).
// Tham chieu viet rieng: trang thai + chi so tap n (vi tri tap GIAI MA bang div/mod, khong dung bo dem tang dan nhu RTL)
// + thanh ghi tre first/last/cout. So sanh moi cycle o negedge + 1 (dau vao da lai, to hop da on dinh).
module fsm_sva (
    input logic clk, rst_n, frame_start,
    input logic [2:0] K_i, input logic [3:0] ncin_i, ncout_i, input logic [9:0] oh_i, ow_i, input logic skip_i,
    input logic wld, bld, sld, wr, af,
    input logic busy, done, tap, input logic [9:0] oy, ox, input logic [2:0] ky, kx, cin, cout,
    input logic bias_en, input logic [5:0] bias_base, input logic first, last,
    // tang trong
    input logic [2:0] fsm_i, input logic [9:0] oy_i, ox_i, input logic [2:0] cout_i,
    input logic [4:0] ky_i, kx_i, input logic [2:0] cin_i
);
    // st: 0 IDLE, 1 LW, 2 LB, 3 RUN, 4 DRAIN, 5 DONE, 6 LS (cung ma hoa RTL, chi dung cho kiem tra trong)
    int st, n, dcnt;
    int v_oy, v_ox, v_ct, v_ky, v_kx, v_cin;
    bit pf [5];
    bit pl [5];
    int pc [5];
    int gs, tt, boundary;
    int d_oy, d_ox, d_ct, d_ky, d_kx, d_cin, r;

    function automatic int gsz();
        return int'(K_i) * int'(K_i) * int'(ncin_i);
    endfunction
    function automatic int total();
        return int'(oh_i) * int'(ow_i) * int'(ncout_i) * gsz();
    endfunction

    task automatic decode(input int nn);
        d_cin = nn % int'(ncin_i);
        r = nn / int'(ncin_i);
        d_kx = r % int'(K_i);
        r = r / int'(K_i);
        d_ky = r % int'(K_i);
        r = r / int'(K_i);
        d_ct = r % int'(ncout_i);
        r = r / int'(ncout_i);
        d_ox = r % int'(ow_i);
        d_oy = r / int'(ow_i);
    endtask

    int oyp = 0;
    bit fixed_mode = 0;
    initial if ($test$plusargs("fixed")) fixed_mode = 1;
    function automatic bit tapf();
        if (st != 3) return 0;
        return !((!wr) || (((n % gsz()) == 0) && af) || (fixed_mode && (v_oy != oyp)));
    endfunction

    task automatic clr();
        st = 0; n = 0; dcnt = 0;
        v_oy = 0; v_ox = 0; v_ct = 0; v_ky = 0; v_kx = 0; v_cin = 0;
        for (int i = 0; i < 5; i++) begin pf[i] = 0; pl[i] = 0; pc[i] = 0; end
    endtask

    initial clr();

    bit  t_now, p0f, p0l;
    int  oyp_n;
    int  p0c;
    int  nst;
    longint unsigned st_cnt [7];
    longint unsigned n_checks = 0, n_tap = 0, n_stall = 0, n_done = 0;
    initial for (int i = 0; i < 7; i++) st_cnt[i] = 0;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            clr(); oyp = 0;
        end else begin
            t_now = tapf();
            oyp_n = v_oy;
            nst = st;
            gs = gsz();
            p0f = t_now && ((n % gs) == 0);
            p0l = t_now && ((n % gs) == gs - 1);
            p0c = v_ct;
            case (st)
                0: begin n = 0; dcnt = 0; v_oy = 0; v_ox = 0; v_ct = 0; v_ky = 0; v_kx = 0; v_cin = 0; if (frame_start) nst = 1; end
                1: if (wld) nst = 2;
                2: if (bld) nst = skip_i ? 6 : 3;
                6: if (sld) nst = 3;
                3: if (t_now) begin
                    if (n == total() - 1) nst = 4;
                    n = n + 1;
                    decode(n);
                    v_oy = d_oy; v_ox = d_ox; v_ct = d_ct; v_ky = d_ky; v_kx = d_kx; v_cin = d_cin;
                end
                4: begin if (dcnt == 9) nst = 5; dcnt = dcnt + 1; end
                5: begin dcnt = 0; nst = 0; end
                default: ;
            endcase
            for (int i = 4; i > 0; i--) begin pf[i] = pf[i-1]; pl[i] = pl[i-1]; pc[i] = pc[i-1]; end
            pf[0] = p0f; pl[0] = p0l; pc[0] = p0c;
            oyp = oyp_n;
            st = nst;
        end
    end

    // ---------------- so sanh tung cycle ----------------
    int e_oy, e_ox, e_ct, e_ky, e_kx, e_cin;
    bit e_tap;
    always @(negedge clk) begin
        #1;
        n_checks++;
        st_cnt[st]++;
        e_tap = tapf();
        assert (busy === (st == 1 || st == 2 || st == 6 || st == 3 || st == 4)) else $error("SVA-F1: busy=%0b o trang thai %0d", busy, st);
        assert (done === (st == 5)) else $error("SVA-F2: done=%0b o trang thai %0d", done, st);
        assert (tap === e_tap) else $error("SVA-F3: tap_rd_en=%0b, mong doi %0b (st=%0d n=%0d wr=%0b af=%0b)", tap, e_tap, st, n, wr, af);
        if (e_tap) begin
            n_tap++;
            decode(n);
            assert (int'(oy) === d_oy && int'(ox) === d_ox && int'(cout) === d_ct && int'(ky) === d_ky && int'(kx) === d_kx && int'(cin) === d_cin)
                else $error("SVA-F4: tap n=%0d = (oy %0d ox %0d ct %0d ky %0d kx %0d cin %0d), mong doi (%0d %0d %0d %0d %0d %0d)",
                            n, oy, ox, cout, ky, kx, cin, d_oy, d_ox, d_ct, d_ky, d_kx, d_cin);
        end else if (st == 3) n_stall++;
        if (st == 5) n_done++;
        assert (first === pf[4]) else $error("SVA-F5: first_in_acc=%0b, mong doi %0b", first, pf[4]);
        assert (last === pl[4]) else $error("SVA-F5: last_in_acc=%0b, mong doi %0b", last, pl[4]);
        assert (bias_en === pl[4]) else $error("SVA-F6: bias_rd_en=%0b, mong doi %0b", bias_en, pl[4]);
        if (pl[4]) assert (int'(bias_base) === pc[4] * 8) else $error("SVA-F6: bias_rd_base=%0d, mong doi %0d", bias_base, pc[4] * 8);
        // tang trong
        assert (int'(fsm_i) === st) else $error("SVA-F7: fsm_q=%0d, mong doi %0d", fsm_i, st);
        assert (int'(oy_i) === v_oy && int'(ox_i) === v_ox && int'(cout_i) === v_ct && int'(ky_i) === v_ky && int'(kx_i) === v_kx && int'(cin_i) === v_cin)
            else $error("SVA-F8: bo dem trong (oy %0d ox %0d ct %0d ky %0d kx %0d cin %0d), mong doi (%0d %0d %0d %0d %0d %0d)",
                        oy_i, ox_i, cout_i, ky_i, kx_i, cin_i, v_oy, v_ox, v_ct, v_ky, v_kx, v_cin);
    end

    always @(negedge rst_n) begin
        #1;
        assert (!busy && !done && !tap && !first && !last && !bias_en && fsm_i === 3'd0 && oy_i === 10'd0 && cin_i === 3'd0)
            else $error("SVA-F9: reset khong xoa ngay trang thai/bo dem/co");
    end

    // thuoc tinh dong thoi
    assert property (@(posedge clk) disable iff (!rst_n) done |=> !done) else $error("SVA-F10: done keo dai > 1 cycle");
    assert property (@(posedge clk) disable iff (!rst_n) tap |-> busy) else $error("SVA-F11: tap_rd_en khi busy = 0");
    assert property (@(posedge clk) disable iff (!rst_n) done |-> !busy) else $error("SVA-F12: done va busy cung 1");
endmodule
