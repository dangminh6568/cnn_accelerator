// Testbench SV tu kiem cho `adder_tree` (Verilator --timing --assert --coverage).
// Bo sung cho cocotb: SVA + code coverage + toggle tu dem. Model SV doc lap, cycle-accurate.
`timescale 1ns/1ps
module tb_adder_tree;
    logic          clk = 0;
    logic          rst_n;
    logic          pe_valid_in;
    logic [1023:0] pe_flat;
    logic [159:0]  tree_flat;
    logic          tree_out_valid;
    logic [543:0]  stg1_flat;
    logic [287:0]  stg2_flat;
    logic          v1, v2;

    adder_tree_wrap dut (.clk, .rst_n, .pe_valid_in, .pe_flat, .tree_flat, .tree_out_valid,
                         .stg1_flat, .stg2_flat, .v1, .v2);
    adder_tree_sva  sva (.clk, .rst_n, .pe_valid_in, .pe_flat, .tree_flat, .tree_out_valid,
                         .stg1_flat, .stg2_flat, .v1, .v2);
    always #5 clk = ~clk;

    int g_pe [64];                       // g_pe[8*i+j]
    int m_s1 [4][8], m_s2 [2][8], m_out [8];
    bit m_v1, m_v2, m_vo;
    int errors = 0, cycles = 0, seed = 1;

    // toggle tu dem: Verilator khong do toggle mang rong
    logic [1023:0] tg_p_prev = '0, tg_p_rise = '0, tg_p_fall = '0;
    logic [159:0]  tg_t_prev = '0, tg_t_rise = '0, tg_t_fall = '0;

    task automatic model_reset();
        for (int k = 0; k < 4; k++) for (int j = 0; j < 8; j++) m_s1[k][j] = 0;
        for (int k = 0; k < 2; k++) for (int j = 0; j < 8; j++) m_s2[k][j] = 0;
        for (int j = 0; j < 8; j++) m_out[j] = 0;
        m_v1 = 0; m_v2 = 0; m_vo = 0;
    endtask

    task automatic model_edge(input bit v);
        int n1 [4][8]; int n2 [2][8]; int no [8];
        n1 = m_s1; n2 = m_s2; no = m_out;
        if (v) for (int k = 0; k < 4; k++) for (int j = 0; j < 8; j++)
            n1[k][j] = g_pe[8*(2*k)+j] + g_pe[8*(2*k+1)+j];
        if (m_v1) for (int k = 0; k < 2; k++) for (int j = 0; j < 8; j++)
            n2[k][j] = m_s1[2*k][j] + m_s1[2*k+1][j];
        if (m_v2) for (int j = 0; j < 8; j++) no[j] = m_s2[0][j] + m_s2[1][j];
        m_vo = m_v2; m_v2 = m_v1; m_v1 = v;
        m_s1 = n1; m_s2 = n2; m_out = no;
    endtask

    // Luu y (--timing): gan CA VECTOR, khong gan tung phan bit trong khoi timing
    task automatic drive(input bit v, input bit r);
        logic [1023:0] p_tmp;
        p_tmp = '0;
        for (int k = 0; k < 64; k++) p_tmp[16*k +: 16] = g_pe[k][15:0];
        pe_valid_in = v; rst_n = r; pe_flat = p_tmp;
    endtask

    function automatic bit state_ok();
        bit ok = 1;
        if (tree_out_valid !== m_vo || v1 !== m_v1 || v2 !== m_v2) return 0;
        for (int j = 0; j < 8; j++) begin
            if (signed'(tree_flat[20*j +: 20]) !== m_out[j]) ok = 0;
            for (int k = 0; k < 4; k++) if (signed'(stg1_flat[17*(8*k+j) +: 17]) !== m_s1[k][j]) ok = 0;
            for (int k = 0; k < 2; k++) if (signed'(stg2_flat[18*(8*k+j) +: 18]) !== m_s2[k][j]) ok = 0;
        end
        return ok;
    endfunction

    task automatic cyc(input bit v, input bit r);
        if (!r && rst_n) begin                          // ha reset bat dong bo giua cycle
            model_reset();
            drive(v, 1'b0);
            #1;
            if (!state_ok()) begin errors++; $display("ERR reset bat dong bo khong xoa het"); end
        end else begin
            drive(v, r);
            #1;                                          // duong to hop vao->ra: van la trang thai cu
            if (!state_ok()) begin errors++; $display("ERR t=%0t duong to hop vao->ra / trang thai cu sai", $time); end
        end
        @(posedge clk);
        if (!r) model_reset(); else model_edge(v);
        @(negedge clk);
        cycles++;
        tg_p_rise |= ~tg_p_prev & pe_flat;   tg_p_fall |= tg_p_prev & ~pe_flat;   tg_p_prev = pe_flat;
        tg_t_rise |= ~tg_t_prev & tree_flat; tg_t_fall |= tg_t_prev & ~tree_flat; tg_t_prev = tree_flat;
        if (!state_ok()) begin
            errors++;
            $display("ERR t=%0t trang thai sai: valid out=%b v1=%b v2=%b model %b %b %b; tree[0]=%0d model %0d",
                     $time, tree_out_valid, v1, v2, m_vo, m_v1, m_v2, signed'(tree_flat[19:0]), m_out[0]);
        end
    endtask

    function automatic int rnd16(input int mode);       // mode 0: toan dai INT16; 1: dai PE thien lech cuc tri
        int c = $urandom_range(0, 9);
        if (mode == 0) return $urandom_range(0, 65535) - 32768;
        case (c)
            0: return -16256; 1: return 16384; 2: return 0; 3: return -1; 4: return 1;
            default: return $urandom_range(0, 32640) - 16256;
        endcase
    endfunction
    task automatic rand_pe();
        int mode = $urandom_range(0, 1);
        for (int k = 0; k < 64; k++) g_pe[k] = rnd16(mode);
    endtask
    task automatic fill(input int v);
        for (int k = 0; k < 64; k++) g_pe[k] = v;
    endtask

    initial begin
        void'($value$plusargs("SEED=%d", seed));
        void'($urandom(seed));
        rst_n = 0; pe_valid_in = 0; model_reset(); fill(0); drive(0, 0);
        @(negedge clk); @(posedge clk); @(negedge clk);

        // TREE-01: dau van tay
        for (int k = 0; k < 64; k++) g_pe[k] = (k + 1) * ((k % 2) ? -37 : 37);
        cyc(1, 1); repeat (4) cyc(0, 1);
        // TREE-02: co lap lane
        for (int p = 0; p < 64; p++) begin
            fill(0); g_pe[p] = ((p * 131) % 30000 + 1) * ((p % 2) ? -1 : 1);
            cyc(1, 1);
        end
        repeat (4) cyc(0, 1);
        // TREE-03: cuc tri
        fill(16384); cyc(1, 1); cyc(0, 1);
        fill(-16256); cyc(1, 1); cyc(0, 1);
        fill(32767); cyc(1, 1); cyc(0, 1);
        fill(-32768); cyc(1, 1); cyc(0, 1);
        for (int h = 0; h < 2; h++) for (int sgn = 0; sgn < 2; sgn++) begin
            fill(0); for (int i = 4*h; i < 4*h + 4; i++) for (int j = 0; j < 8; j++) g_pe[8*i+j] = sgn ? -32768 : 32767;
            cyc(1, 1); cyc(0, 1);
        end
        for (int k = 0; k < 4; k++) for (int sgn = 0; sgn < 2; sgn++) begin
            fill(0); for (int i = 2*k; i < 2*k + 2; i++) for (int j = 0; j < 8; j++) g_pe[8*i+j] = sgn ? -32768 : 32767;
            cyc(1, 1); cyc(0, 1);
        end
        fill(16384); for (int i = 4; i < 8; i++) for (int j = 0; j < 8; j++) g_pe[8*i+j] = 0;
        cyc(1, 1); cyc(0, 1);
        repeat (4) cyc(0, 1);

        // TREE-04: valid moi cycle
        repeat (30000) begin rand_pe(); cyc(1, 1); end
        // TREE-05/06
        repeat (2500) begin
            repeat ($urandom_range(1, 12)) begin rand_pe(); cyc(1, 1); end
            repeat ($urandom_range(1, 12)) begin rand_pe(); cyc(0, 1); end
        end
        // TREE-07: reset khi du lieu o cac tang khac nhau
        for (int nb = 0; nb < 6; nb++) for (int gb = 0; gb < 4; gb++) begin
            repeat (nb) begin rand_pe(); cyc(1, 1); end
            repeat (gb) begin rand_pe(); cyc(0, 1); end
            rand_pe(); cyc($urandom_range(0, 1), 0);
            repeat ($urandom_range(0, 2)) begin rand_pe(); cyc(1, 0); end
            rand_pe(); cyc(1, 1);
            repeat (4) begin rand_pe(); cyc(0, 1); end
        end
        // TREE-10
        repeat (40000) begin
            int r = $urandom_range(0, 99);
            rand_pe();
            if (r < 1) begin repeat ($urandom_range(1, 3)) begin rand_pe(); cyc($urandom_range(0, 1), 0); end cyc(0, 1); end
            else if (r < 45) cyc(0, 1);
            else cyc(1, 1);
        end

        $display("TB_TREE cycles=%0d errors=%0d", cycles, errors);
        $display("TB_TREE toggle(rise/fall): pe_in %0d/%0d of 1024, tree_out %0d/%0d of 160",
                 $countones(tg_p_rise), $countones(tg_p_fall), $countones(tg_t_rise), $countones(tg_t_fall));
        begin
            bit tog_full;
            tog_full = (&tg_p_rise) && (&tg_p_fall) && (&tg_t_rise) && (&tg_t_fall);
            if (errors == 0 && tog_full) $display("TB_TREE RESULT: PASS");
            else                         $display("TB_TREE RESULT: FAIL");
        end
        $finish;
    end
    initial begin #400_000_000; $display("TB_TREE RESULT: FAIL (timeout)"); $finish; end
endmodule
