// Testbench SV tu kiem cho `pe_array` (Verilator --timing --assert --coverage).
// Bo sung cho cocotb: assertion SVA + code coverage. Model SV doc lap, scoreboard cycle-accurate.
`timescale 1ns/1ps
module tb_pe_array;
    logic          clk = 0;
    logic          rst_n;
    logic          valid_in;
    logic [63:0]   act_flat;
    logic [511:0]  weight_flat;
    logic [1023:0] product_flat;
    logic          valid_out;
    logic [63:0]   pe_valids;

    pe_array_wrap dut (.clk, .rst_n, .valid_in, .act_flat, .weight_flat,
                       .product_flat, .valid_out, .pe_valids);
    pe_array_sva  sva (.clk, .rst_n, .valid_in, .act_flat, .weight_flat,
                       .product_flat, .valid_out, .pe_valids);

    always #5 clk = ~clk;

    // stimulus (int, co dau) va model (so nguyen)
    int g_act [8];
    int g_w   [64];            // g_w[8*i + j] = weight[i][j]
    int m_prod [64];
    bit m_valid;
    int errors = 0, softv = 0, cycles = 0;
    int seed = 1;

    // Toggle coverage TU DO: Verilator khong do toggle cho weight_in/product_out (mang rong) va gop coverage
    // cua 64 PE thanh mot. Theo doi tung bit cua cac vector flatten: moi bit phai tung len 1 va tung xuong 0.
    logic [1023:0] tg_p_prev = '0, tg_p_rise = '0, tg_p_fall = '0;
    logic [511:0]  tg_w_prev = '0, tg_w_rise = '0, tg_w_fall = '0;
    logic [63:0]   tg_a_prev = '0, tg_a_rise = '0, tg_a_fall = '0;

    task automatic model_reset();
        for (int k = 0; k < 64; k++) m_prod[k] = 0;
        m_valid = 0;
    endtask

    // Luu y (Verilator 5.020 --timing): gan TUNG PHAN BIT (act_flat[7:0] = ...) len vector trong khoi
    // timing KHONG kich hoat logic to hop phia sau; gan CA VECTOR thi dung. Vi vay dong goi vao bien
    // tam roi gan mot lan.
    task automatic drive(input bit v, input bit r);
        logic [63:0]  a_tmp;
        logic [511:0] w_tmp;
        a_tmp = '0; w_tmp = '0;
        for (int i = 0; i < 8; i++)  a_tmp[8*i +: 8] = g_act[i][7:0];
        for (int k = 0; k < 64; k++) w_tmp[8*k +: 8] = g_w[k][7:0];
        valid_in = v; rst_n = r;
        act_flat = a_tmp; weight_flat = w_tmp;
    endtask

    function automatic bit all_zero_out();
        return (product_flat == '0) && (valid_out == 1'b0) && (pe_valids == '0);
    endfunction

    // 1 cycle bat dau o canh xuong
    task automatic cyc(input bit v, input bit r);
        if (!r && rst_n) begin               // ha reset bat dong bo giua cycle
            model_reset();
            drive(v, 1'b0);
            #1;
            if (!all_zero_out()) begin errors++; $display("ERR async reset khong xoa het dau ra"); end
        end else begin
            drive(v, r);
            // Khong co duong to hop vao->ra: sau khi doi dau vao, dau ra van la trang thai cu cho den canh len.
            // (Thieu kiem nay thi valid_out to hop trung khit valid_out tre 1 cycle tai diem lay mau o negedge.)
            #1;
            if (valid_out !== m_valid || pe_valids !== {64{m_valid}}) begin
                errors++; $display("ERR t=%0t duong to hop vao->ra: valid_out=%b pe_valids=%h, model cu=%b",
                                   $time, valid_out, pe_valids, m_valid);
            end else if (m_valid) begin
                for (int k = 0; k < 64; k++)
                    if (signed'(product_flat[16*k +: 16]) !== m_prod[k]) begin
                        errors++;
                        $display("ERR t=%0t duong to hop vao->ra: product[%0d][%0d]=%0d model cu=%0d", $time,
                                 k/8, k%8, signed'(product_flat[16*k +: 16]), m_prod[k]);
                    end
            end
        end
        @(posedge clk);
        if (!r) model_reset();
        else begin
            m_valid = v;
            if (v) for (int k = 0; k < 64; k++) m_prod[k] = g_act[k/8] * g_w[k];
        end
        @(negedge clk);
        cycles++;
        tg_p_rise |= ~tg_p_prev & product_flat;  tg_p_fall |= tg_p_prev & ~product_flat;  tg_p_prev = product_flat;
        tg_w_rise |= ~tg_w_prev & weight_flat;   tg_w_fall |= tg_w_prev & ~weight_flat;   tg_w_prev = weight_flat;
        tg_a_rise |= ~tg_a_prev & act_flat;      tg_a_fall |= tg_a_prev & ~act_flat;      tg_a_prev = act_flat;
        if (valid_out !== m_valid) begin
            errors++; $display("ERR t=%0t valid_out=%b model=%b", $time, valid_out, m_valid);
        end else begin
            for (int k = 0; k < 64; k++) begin
                if (signed'(product_flat[16*k +: 16]) !== m_prod[k]) begin
                    if (m_valid) begin
                        errors++;
                        $display("ERR t=%0t product[%0d][%0d]=%0d model=%0d", $time, k/8, k%8,
                                 signed'(product_flat[16*k +: 16]), m_prod[k]);
                    end else softv++;
                end
            end
        end
        if (pe_valids !== {64{valid_out}}) begin
            errors++; $display("ERR t=%0t pe_valids=%h khac valid_out=%b", $time, pe_valids, valid_out);
        end
    endtask

    function automatic int rnd8();
        int c = $urandom_range(0, 9);
        case (c)
            0: return -128; 1: return 127; 2: return 0; 3: return -1; 4: return 1;
            default: return $urandom_range(0, 255) - 128;
        endcase
    endfunction

    task automatic rand_all();
        for (int i = 0; i < 8; i++) g_act[i] = rnd8();
        for (int k = 0; k < 64; k++) g_w[k] = rnd8();
    endtask

    function automatic int s8(input int x);   // 0..255 -> -128..127
        int y = x & 255;
        return (y >= 128) ? y - 256 : y;
    endfunction

    initial begin
        int c_i [8];
        int d_k [64];
        void'($value$plusargs("SEED=%d", seed));
        void'($urandom(seed));
        for (int i = 0; i < 8; i++) c_i[i] = 37 * i;
        for (int i = 0; i < 8; i++) for (int j = 0; j < 8; j++) d_k[8*i + j] = 11 * i + 29 * j + 5;

        rst_n = 0; valid_in = 0; model_reset();
        for (int i = 0; i < 8; i++) g_act[i] = 0;
        for (int k = 0; k < 64; k++) g_w[k] = 0;
        drive(0, 0);
        @(negedge clk);
        @(posedge clk); @(negedge clk);

        // PEA-01: dau van tay
        for (int i = 0; i < 8; i++) g_act[i] = 2 * i + 3;
        for (int k = 0; k < 64; k++) g_w[k] = k + 1;
        cyc(0, 1);
        cyc(1, 1); cyc(0, 1); cyc(0, 1);

        // PEA-02: co lap weight (one-hot)
        for (int p = 0; p < 64; p++) begin
            for (int i = 0; i < 8; i++) g_act[i] = 2 * i + 3;
            for (int k = 0; k < 64; k++) g_w[k] = 0;
            g_w[p] = ((p * 3) % 101 + 1) * ((p % 2) ? -1 : 1);
            cyc(1, 1);
        end
        // PEA-03: co lap act (one-hot hang)
        for (int p = 0; p < 8; p++) begin
            for (int i = 0; i < 8; i++) g_act[i] = 0;
            g_act[p] = (p % 2) ? -(p + 5) : (p + 5);
            for (int k = 0; k < 64; k++) g_w[k] = ((k * 7) % 100 + 1) * ((k % 3 == 0) ? -1 : 1);
            cyc(1, 1);
        end

        // PEA-04: vet can dong thoi moi PE
        for (int n = 0; n < 65536; n++) begin
            for (int i = 0; i < 8; i++) g_act[i] = s8((n >> 8) + c_i[i]);
            for (int k = 0; k < 64; k++) g_w[k] = s8((n & 255) + d_k[k]);
            cyc(1, 1);
        end

        // PEA-05/06/07: valid ngau nhien co gap, rac khi valid=0
        repeat (3000) begin
            repeat ($urandom_range(1, 16)) begin rand_all(); cyc(1, 1); end
            repeat ($urandom_range(1, 16)) begin rand_all(); cyc(0, 1); end
        end

        // PEA-08: reset giua cycle, tat ca lane != 0 truoc reset
        for (int vin = 0; vin < 2; vin++) begin
            for (int vout = 0; vout < 2; vout++) begin
                for (int nz = 0; nz < 2; nz++) begin
                    for (int i = 0; i < 8; i++) g_act[i] = nz ? (i + 2) : 0;
                    for (int k = 0; k < 64; k++) g_w[k] = (k % 50) + 1;
                    cyc(1, 1);
                    if (!vout) begin rand_all(); cyc(0, 1); end
                    rand_all(); cyc(vin[0], 0);
                    repeat (2) begin rand_all(); cyc(1, 0); end
                    rand_all(); cyc(1, 1);
                    rand_all(); cyc(0, 1);
                end
            end
        end

        // PEA-10: chay dai, reset ngau nhien
        repeat (60000) begin
            int r = $urandom_range(0, 99);
            rand_all();
            if (r < 1)       begin repeat ($urandom_range(1, 3)) begin rand_all(); cyc($urandom_range(0, 1), 0); end end
            else if (r < 45) cyc(0, 1);
            else             cyc(1, 1);
        end

        $display("TB_PEA cycles=%0d errors=%0d soft_hold=%0d", cycles, errors, softv);
        $display("TB_PEA toggle(rise/fall): product %0d/%0d of 1024, weight %0d/%0d of 512, act %0d/%0d of 64",
                 $countones(tg_p_rise), $countones(tg_p_fall), $countones(tg_w_rise), $countones(tg_w_fall),
                 $countones(tg_a_rise), $countones(tg_a_fall));
        begin
            bit tog_full;
            tog_full = (&tg_p_rise) && (&tg_p_fall) && (&tg_w_rise) && (&tg_w_fall) && (&tg_a_rise) && (&tg_a_fall);
            if (errors == 0 && softv == 0 && tog_full) $display("TB_PEA RESULT: PASS");
            else                                       $display("TB_PEA RESULT: FAIL");
        end
        $finish;
    end

    initial begin #200_000_000; $display("TB_PEA RESULT: FAIL (timeout)"); $finish; end
endmodule
