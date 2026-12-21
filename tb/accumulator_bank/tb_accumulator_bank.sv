// Testbench SV tu kiem cho `accumulator_bank` (Verilator --timing --assert --coverage).
// Bo sung cho cocotb: SVA + code coverage + toggle tu dem. Model SV doc lap (longint), cycle-accurate.
`timescale 1ns/1ps
module tb_accumulator_bank;
    logic          clk = 0;
    logic          rst_n;
    logic          tree_valid_in;
    logic [159:0]  tree_flat;
    logic          first_in, last_in;
    logic [255:0]  acc_flat;
    logic          acc_out_valid;
    logic [255:0]  accreg_flat;

    accumulator_bank_wrap dut (.clk, .rst_n, .tree_valid_in, .tree_flat, .first_in, .last_in,
                               .acc_flat, .acc_out_valid, .accreg_flat);
    accumulator_bank_sva  sva (.clk, .rst_n, .tree_valid_in, .tree_flat, .first_in, .last_in,
                               .acc_flat, .acc_out_valid, .accreg_flat);
    always #5 clk = ~clk;

    int g_t [8];
    longint m_acc [8], m_out [8];
    bit m_v, m_fresh;
    int errors = 0, cycles = 0, seed = 1;

    logic [159:0] tg_t_prev = '0, tg_t_rise = '0, tg_t_fall = '0;
    logic [255:0] tg_a_prev = '0, tg_a_rise = '0, tg_a_fall = '0;

    task automatic model_reset();
        for (int j = 0; j < 8; j++) begin m_acc[j] = 0; m_out[j] = 0; end
        m_v = 0; m_fresh = 1;
    endtask

    task automatic model_edge(input bit v, input bit f, input bit l);
        longint n_acc [8]; longint n_out [8]; bit n_v;
        n_acc = m_acc; n_out = m_out; n_v = 0;
        if (v) begin
            for (int j = 0; j < 8; j++) begin
                n_acc[j] = (f ? 0 : m_acc[j]) + g_t[j];
                if (l) n_out[j] = (f ? 0 : m_acc[j]) + g_t[j];
            end
            n_v = l; m_fresh = 0;
        end
        m_acc = n_acc; m_out = n_out; m_v = n_v;
    endtask

    task automatic drive(input bit v, input bit f, input bit l, input bit r);
        logic [159:0] t_tmp;
        t_tmp = '0;
        for (int j = 0; j < 8; j++) t_tmp[20*j +: 20] = g_t[j][19:0];
        tree_valid_in = v; first_in = f; last_in = l; rst_n = r; tree_flat = t_tmp;
    endtask

    function automatic bit state_ok();
        if (acc_out_valid !== m_v) return 0;
        for (int j = 0; j < 8; j++) begin
            if (signed'(accreg_flat[32*j +: 32]) !== m_acc[j][31:0] && !m_fresh) return 0;
            if (signed'(acc_flat[32*j +: 32]) !== m_out[j][31:0] && m_v) return 0;
        end
        return 1;
    endfunction

    task automatic cyc(input bit v, input bit f, input bit l, input bit r);
        if (!r && rst_n) begin
            model_reset();
            drive(v, f, l, 1'b0);
            #1;
            if (!state_ok()) begin errors++; $display("ERR reset bat dong bo khong xoa het"); end
        end else begin
            drive(v, f, l, r);
            #1;                                          // duong to hop vao->ra: van la trang thai cu
            if (!state_ok()) begin errors++; $display("ERR t=%0t duong to hop vao->ra", $time); end
        end
        @(posedge clk);
        if (!r) model_reset(); else model_edge(v, f, l);
        @(negedge clk);
        cycles++;
        tg_t_rise |= ~tg_t_prev & tree_flat; tg_t_fall |= tg_t_prev & ~tree_flat; tg_t_prev = tree_flat;
        tg_a_rise |= ~tg_a_prev & acc_flat;  tg_a_fall |= tg_a_prev & ~acc_flat;  tg_a_prev = acc_flat;
        if (!state_ok()) begin
            errors++;
            $display("ERR t=%0t trang thai sai: valid=%b model %b; acc_reg[0]=%0d model %0d; acc_out[0]=%0d model %0d",
                     $time, acc_out_valid, m_v, signed'(accreg_flat[31:0]), m_acc[0], signed'(acc_flat[31:0]), m_out[0]);
        end
    endtask

    function automatic int rnd_t(input int mode);
        int c = $urandom_range(0, 9);
        if (mode == 0) return $urandom_range(0, 1048575) - 524288;
        case (c)
            0: return 131072; 1: return -131072; 2: return -130048; 3: return 0; 4: return -1; 5: return 1;
            default: return $urandom_range(0, 261120) - 130048;
        endcase
    endfunction
    task automatic rand_t();
        int mode = $urandom_range(0, 1);
        for (int j = 0; j < 8; j++) g_t[j] = rnd_t(mode);
    endtask
    task automatic fill_t(input int v);
        for (int j = 0; j < 8; j++) g_t[j] = v;
    endtask
    task automatic bubble();
        rand_t(); cyc(0, $urandom_range(0, 1), $urandom_range(0, 1), 1);
    endtask
    // group n tap voi gia tri do fill (mode: 0 ngau nhien, 1 +131072, 2 -131072, 3 +524287, 4 -524288)
    task automatic group(input int n, input int mode, input bit bub);
        for (int k = 0; k < n; k++) begin
            if (bub && $urandom_range(0, 3) == 0) repeat ($urandom_range(1, 3)) bubble();
            case (mode)
                0: rand_t();
                1: fill_t(131072);
                2: fill_t(-131072);
                3: fill_t(524287);
                default: fill_t(-524288);
            endcase
            cyc(1, k == 0, k == n - 1, 1);
        end
    endtask

    initial begin
        void'($value$plusargs("SEED=%d", seed));
        void'($urandom(seed));
        rst_n = 0; tree_valid_in = 0; first_in = 0; last_in = 0; model_reset(); fill_t(0); drive(0, 0, 0, 0);
        @(negedge clk); @(posedge clk); @(negedge clk);
        fill_t(0); cyc(0, 0, 0, 1);

        // ACC-01/02: group nho, dau, am dau tien
        for (int n = 2; n <= 9; n++) begin group(n, 0, 0); repeat (2) bubble(); end
        for (int j = 0; j < 8; j++) g_t[j] = -(j + 1) * 101;
        cyc(1, 1, 0, 1); cyc(1, 0, 0, 1); cyc(1, 0, 1, 1); bubble();
        // ACC-03: group 1 tap sau group lon
        group(10, 1, 0);
        repeat (10) group(1, 0, 0);
        repeat (50) begin group(1, 0, 0); group(2, 0, 0); end
        // ACC-04: group dai cuc tri
        group(199, 1, 0); group(199, 2, 0); group(200, 1, 0); group(200, 2, 0);
        group(4000, 3, 0); group(4000, 4, 0);
        repeat (2) bubble();
        // ACC-05/06: bong bong, nhieu group lien tiep
        repeat (600) group($urandom_range(1, 10), 0, 1);
        repeat (300) begin group($urandom_range(1, 9), 0, 0); repeat ($urandom_range(0, 3)) bubble(); end
        // ACC-08: reset giua group
        for (int c = 0; c < 60; c++) begin
            int n = $urandom_range(2, 6), cut = c % (n + 1);
            for (int k = 0; k < cut; k++) begin rand_t(); cyc(1, k == 0, k == n - 1, 1); end
            if (c % 3 == 0) bubble();
            rand_t(); cyc($urandom_range(0, 1), $urandom_range(0, 1), $urandom_range(0, 1), 0);
            repeat ($urandom_range(0, 2)) begin rand_t(); cyc(1, 1, 1, 0); end
            group($urandom_range(1, 4), 0, 0);
            repeat (2) bubble();
        end
        // ACC-11: dai ngau nhien co reset
        repeat (4000) begin
            int r = $urandom_range(0, 99);
            if (r < 3) begin
                rand_t(); cyc($urandom_range(0, 1), $urandom_range(0, 1), $urandom_range(0, 1), 0);
                repeat ($urandom_range(0, 2)) begin rand_t(); cyc($urandom_range(0, 1), $urandom_range(0, 1), $urandom_range(0, 1), 0); end
                fill_t(0); cyc(0, 0, 0, 1);
            end else begin
                int lens [10] = '{1, 1, 2, 3, 4, 8, 9, 20, 72, 73};
                group(lens[$urandom_range(0, 9)], 0, $urandom_range(0, 1));
            end
        end

        $display("TB_ACC cycles=%0d errors=%0d", cycles, errors);
        $display("TB_ACC toggle(rise/fall): tree_in %0d/%0d of 160, acc_out %0d/%0d of 256",
                 $countones(tg_t_rise), $countones(tg_t_fall), $countones(tg_a_rise), $countones(tg_a_fall));
        begin
            bit tog_full;
            tog_full = (&tg_t_rise) && (&tg_t_fall) && (&tg_a_rise) && (&tg_a_fall);
            if (errors == 0 && tog_full) $display("TB_ACC RESULT: PASS");
            else                         $display("TB_ACC RESULT: FAIL");
        end
        $finish;
    end
    initial begin #800_000_000; $display("TB_ACC RESULT: FAIL (timeout)"); $finish; end
endmodule
