// Tich hop control_fsm THAT + output_fifo THAT + duong tre 9 cycle thay cho datapath (T+9 = quant_valid_out = FIFO valid_in, spec 5.2).
// Muc dich: kiem OI-07 (nguong almost_full khong du bien?) va REQ-SYS-09 (overflow = 0), REQ-FSM-06 phan he thong (done => moi ket qua da o FIFO).
// Tham so: +seed=N +nlayers=N
module tb_sys #(parameter int DLY = 4);
    logic clk = 1'b0;
    always #5 clk = ~clk;
    logic rst_n, frame_start, weight_load_done, bias_load_done, window_ready, ready_out;
    logic [2:0] cfg_kernel_size; logic [3:0] cfg_num_cin_tiles, cfg_num_cout_tiles; logic [9:0] cfg_out_h, cfg_out_w;
    wire busy, done, tap_rd_en, bias_rd_en, first_in_acc, last_in_acc, af;
    wire [9:0] oy, ox; wire [2:0] ky, kx, cin_tile_cnt, cout_tile_cnt; wire [5:0] bias_rd_base;

    control_fsm fsm (.clk(clk), .rst_n(rst_n), .frame_start(frame_start), .cfg_kernel_size(cfg_kernel_size),
                     .cfg_num_cin_tiles(cfg_num_cin_tiles), .cfg_num_cout_tiles(cfg_num_cout_tiles), .cfg_out_h(cfg_out_h), .cfg_out_w(cfg_out_w),
                     .cfg_skip_en(1'b0), .busy(busy), .done(done), .weight_load_done(weight_load_done), .bias_load_done(bias_load_done),
                     .skip_load_done(1'b0), .tap_rd_en(tap_rd_en), .oy(oy), .ox(ox), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),
                     .cout_tile_cnt(cout_tile_cnt), .window_ready(window_ready), .bias_rd_en(bias_rd_en), .bias_rd_base(bias_rd_base),
                     .first_in_acc(first_in_acc), .last_in_acc(last_in_acc), .ofifo_almost_full(af));

    // last_in_acc o T+5; quant_valid_out (= valid_in cua FIFO) o T+9 => tre them 4 tang
    // DLY = 4 theo spec; DLY > 4 chi de do do nhay (OI-07): them 1 tang pipeline la tran FIFO
    logic [DLY-1:0] vd;
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) vd <= '0; else vd <= {vd[DLY-2:0], last_in_acc};
    wire vin = vd[DLY-1];

    logic [31:0] wtag, rtag;
    always_ff @(posedge clk or negedge rst_n) if (!rst_n) wtag <= 0; else if (vin && dut_cnt < 16) wtag <= wtag + 1;
    logic signed [7:0] din [7:0];
    always_comb for (int j = 0; j < 8; j++) din[j] = 8'(wtag + j);
    wire valid_out, ofifo_overflow, ofifo_empty; wire signed [63:0] data_out;
    output_fifo ofifo (.clk(clk), .rst_n(rst_n), .valid_in(vin), .data_in(din), .valid_out(valid_out), .ready_out(ready_out), .data_out(data_out),
                       .ofifo_almost_full(af), .soft_reset(1'b0), .ofifo_overflow(ofifo_overflow), .ofifo_empty(ofifo_empty));
    wire [4:0] dut_cnt = ofifo.count;

    // ----- monitor
    int errs = 0;
    longint unsigned taps = 0, groups = 0, exp_groups = 0, exp_taps = 0, max_cnt = 0, n_layers = 0, n_dones = 0, stall_cyc = 0, n_full = 0, reads = 0;
    int layer_max = 0;
    logic [63:0] expw;
    always @(posedge clk) if (rst_n) begin
        if (tap_rd_en) taps++;
        if (vin && dut_cnt < 16) groups++;
        if (vin && dut_cnt == 16) begin errs++; $error("SYS: ghi vao FIFO day (REQ-SYS-09, OI-07) tai cycle %0t, count=16", $time); end
        if (ofifo_overflow) begin errs++; $error("SYS: ofifo_overflow = 1 (REQ-SYS-09)"); end
        if (dut_cnt > max_cnt) max_cnt <= dut_cnt;
        if (dut_cnt > layer_max) layer_max <= dut_cnt;
        if (dut_cnt == 16) n_full++;
        if (valid_out && ready_out) begin
            for (int j = 0; j < 8; j++) expw[8*j +: 8] = 8'(rtag + j);
            if (data_out !== expw) begin errs++; $error("SYS: thu tu/du lieu output sai: got %h, exp %h", data_out, expw); end
            rtag <= rtag + 1; reads++;
        end
        if (busy && !tap_rd_en && fsm.fsm_q == 3) stall_cyc++;
        if (done) begin
            n_dones++;
            if (groups != exp_groups) begin errs++; $error("SYS: done khi FIFO chi nhan %0d / %0d ket qua (REQ-FSM-06)", groups, exp_groups); end
            if (taps != exp_taps) begin errs++; $error("SYS: so tap %0d, mong doi %0d (REQ-FSM-02)", taps, exp_taps); end
        end
    end
    initial rtag = 0;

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

    longint unsigned seed, nlayers;
    int wr_mode, rd_hold, rd_p, mode, kk, ci, co, oh, ow, wait_c, group_len;
    bit drain_mode;
    longint unsigned worst_hit16 = 0, worst_layers = 0;

    // moi cycle: window_ready va ready_out theo che do
    always @(negedge clk) begin
        window_ready <= (wr_mode == 0) ? 1'b1 : (rnd(100) < (wr_mode == 1 ? 50 : 85));
        if (drain_mode) ready_out <= 1'b1;
        else if (rd_hold > 0) begin ready_out <= 1'b0; rd_hold <= rd_hold - 1; end
        else ready_out <= (rnd(100) < rd_p);
    end

    int tmo;
    initial begin
        if (!$value$plusargs("seed=%d", seed)) seed = 1;
        if (!$value$plusargs("nlayers=%d", nlayers)) nlayers = 300;
        rs = 64'h9E3779B97F4A7C15 ^ (seed * 64'hD1B54A32D192ED03);
        for (int i = 0; i < 8; i++) void'(nxt());
        rst_n = 0; frame_start = 0; weight_load_done = 0; bias_load_done = 0; wr_mode = 0; rd_hold = 0; rd_p = 50; drain_mode = 0;
        cfg_kernel_size = 1; cfg_num_cin_tiles = 1; cfg_num_cout_tiles = 1; cfg_out_h = 1; cfg_out_w = 1; window_ready = 1; ready_out = 0;
        @(negedge clk); @(negedge clk); rst_n = 1; @(negedge clk);
        for (longint unsigned L = 0; L < nlayers; L++) begin
            mode = rnd(10);
            // cau hinh: uu tien nhom 1 tap (K=1, cin=1): truong hop xau nhat cua OI-07
            case (mode)
                0, 1, 2, 3: begin kk = 1; ci = 1; end
                4: begin kk = 1; ci = 1 + rnd(8); end
                5: begin kk = 3; ci = 1; end
                default: begin kk = 1 + 2 * rnd(3); ci = 1 + rnd(8); end
            endcase
            co = (rnd(2) == 0) ? 1 : 1 + rnd(8);
            oh = 1 + rnd(8); ow = 1 + rnd(12);
            if (rnd(4) == 0) begin oh = 8 + rnd(8); ow = 8 + rnd(8); end
            cfg_kernel_size = 3'(kk); cfg_num_cin_tiles = 4'(ci); cfg_num_cout_tiles = 4'(co); cfg_out_h = 10'(oh); cfg_out_w = 10'(ow);
            group_len = kk * kk * ci;
            exp_groups = oh * ow * co; exp_taps = exp_groups * group_len;
            // che do doc / window
            wr_mode = rnd(3);
            case (rnd(6))
                0: begin rd_p = 100; rd_hold = 0; end
                1: begin rd_p = 0; rd_hold = 40 + rnd(160); end      // ready_out thap thoi gian dai, sau do doc cham
                2: begin rd_p = 5 + rnd(20); rd_hold = 0; end
                3: begin rd_p = 50; rd_hold = 0; end
                4: begin rd_p = 100; rd_hold = 80 + rnd(100); end    // giu tha cho FIFO day han roi tha het
                default: begin rd_p = 1 + rnd(100); rd_hold = rnd(100); end
            endcase
            if (rd_p == 0) rd_p = 1;
            drain_mode = 0;
            taps = 0; groups = 0; layer_max = 0;
            // host: frame_start, nap weight / bias cach nhau >= 1 cycle
            @(negedge clk); frame_start = 1; @(negedge clk); frame_start = 0;
            repeat (rnd(4)) @(negedge clk);
            weight_load_done = 1; @(negedge clk); weight_load_done = 0;
            repeat (rnd(3)) @(negedge clk);
            bias_load_done = 1; @(negedge clk); bias_load_done = 0;
            tmo = 0;
            while (!done) begin
                @(negedge clk); tmo++;
                if (tmo > 200 * int'(exp_taps) + 3000) begin errs++; $error("SYS: treo (khong co done) layer %0d K=%0d ci=%0d co=%0d %0dx%0d", L, kk, ci, co, oh, ow); $finish; end
            end
            // sau done: tha doc het FIFO
            drain_mode = 1;
            repeat (3) @(negedge clk);
            tmo = 0;
            while (!ofifo_empty) begin @(negedge clk); tmo++; if (tmo > 2000) begin errs++; $error("SYS: FIFO khong rong sau khi tha doc (treo drain)"); $fatal(1, "SYS: treo drain"); end end
            repeat (2) @(negedge clk);
            n_layers++;
            if (group_len == 1 && layer_max == 16) worst_hit16++;
            if (group_len == 1) worst_layers++;
        end
        $display("SYS_SUMMARY seed=%0d layers=%0d dones=%0d taps_total=%0d groups_read=%0d max_count=%0d full_cycles=%0d worst_layers=%0d worst_hit16=%0d overflow=%0d errs=%0d",
                 seed, n_layers, n_dones, taps, reads, max_cnt, n_full, worst_layers, worst_hit16, ofifo_overflow, errs);
        if (errs != 0) $fatal(1, "SYS: co loi");
        if (n_layers == 0 || reads == 0) $fatal(1, "SYS: vacuous");
        $display("SYS_DONE");
        $finish;
    end
endmodule
