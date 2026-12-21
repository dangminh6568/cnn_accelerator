// Checker cho weight_mem v4.0 (Verilator, 2 trang thai).
// Mo hinh tham chieu viet rieng (khong dung lai cau truc RTL): bo nho + co "da nap" + con tro + cau hinh, tinh bang int.
// So sanh o negedge clk + 1 time unit (RTL va tham chieu da on dinh; tin hieu to hop dung dau vao hien tai).
module weight_sva (
    input logic clk,
    input logic rst_n,
    input logic frame_start,
    input logic [2:0] cfg_kernel_size,
    input logic [3:0] cfg_num_cin_tiles,
    input logic valid_in,
    input logic ready_in,
    input logic [511:0] data_in,
    input logic last_in,
    input logic load_done,
    input logic rd_en,
    input logic [2:0] cout_tile_cnt, ky, kx, cin_tile_cnt,
    input logic rd_valid,
    input logic signed [7:0] rd_weight [7:0][7:0],
    // tang trong
    input logic [10:0] wr_ptr_i,
    input logic [2:0]  kernel_i,
    input logic [3:0]  ncin_i,
    input logic [10:0] rd_addr_i,
    input logic [511:0] mem_i [1599:0]
);
    // ---------------- tham chieu ----------------
    logic [511:0] rmem   [1600];
    bit           rknown [1600];
    int           rptr, rk, rn;
    bit           rrv;
    logic [511:0] rrd;
    bit           rrd_known;
    int           a_rd;
    int           last_wr;           // dia chi vua ghi o canh truoc (-1 neu khong)

    initial begin
        for (int a = 0; a < 1600; a++) begin rmem[a] = '0; rknown[a] = 0; end
        rptr = 0; rk = 0; rn = 0; rrv = 0; rrd = '0; rrd_known = 1; last_wr = -1;
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rptr <= 0; rk <= 0; rn <= 0; rrv <= 0; rrd <= '0; rrd_known <= 1; last_wr <= -1;
        end else begin
            rrv <= rd_en;
            if (rd_en) begin
                a_rd = ((int'(cout_tile_cnt) * rk + int'(ky)) * rk + int'(kx)) * rn + int'(cin_tile_cnt);
                a_rd = a_rd % 2048;                                  // ADDR_W = 11
                if (a_rd < 1600 && rknown[a_rd]) begin rrd <= rmem[a_rd]; rrd_known <= 1; end
                else                              rrd_known <= 0;
            end
            last_wr <= -1;
            if (valid_in && rptr < 1600) begin
                rmem[rptr]   <= data_in;
                rknown[rptr] <= 1;
                last_wr      <= rptr;
            end
            if (frame_start)    rptr <= 0;
            else if (valid_in)  rptr <= last_in ? 0 : ((rptr + 1) % 2048);
            if (frame_start) begin rk <= int'(cfg_kernel_size); rn <= int'(cfg_num_cin_tiles); end
        end
    end

    longint unsigned n_soft_hold = 0;
    longint unsigned n_soft_rst0 = 0;
    longint unsigned n_checks    = 0;
    longint unsigned n_sweeps    = 0;
    bit rst_seen = 0;
    always @(negedge rst_n) rst_seen = 1;

    logic [511:0] flat;
    int exp_addr;
    // ---------------- so sanh tung cycle ----------------
    always @(negedge clk) begin
        #1;
        n_checks++;
        // to hop
        assert (ready_in === 1'b1) else $error("SVA-W1: ready_in != 1");
        assert (load_done === (valid_in && last_in)) else $error("SVA-W3: load_done sai");
        if (rd_en) begin
            exp_addr = ((int'(cout_tile_cnt) * rk + int'(ky)) * rk + int'(kx)) * rn + int'(cin_tile_cnt);
            exp_addr = exp_addr % 2048;
            assert (int'(rd_addr_i) === exp_addr)
                else $error("SVA-W2: rd_addr=%0d, mong doi %0d (K=%0d ncin=%0d)", rd_addr_i, exp_addr, rk, rn);
        end
        // thanh ghi
        assert (rd_valid === rrv) else $error("SVA-W4: rd_valid=%0b, mong doi %0b", rd_valid, rrv);
        assert (int'(wr_ptr_i) === rptr) else $error("SVA-W5: wr_ptr=%0d, mong doi %0d", wr_ptr_i, rptr);
        assert (int'(kernel_i) === rk) else $error("SVA-W6: kernel_size da chot=%0d, mong doi %0d", kernel_i, rk);
        assert (int'(ncin_i) === rn) else $error("SVA-W6: num_cin_tiles da chot=%0d, mong doi %0d", ncin_i, rn);
        for (int i = 0; i < 8; i++) for (int j = 0; j < 8; j++) flat[(i*8 + j)*8 +: 8] = rd_weight[i][j];
        if (rrv) begin
            if (rrd_known) assert (flat === rrd) else $error("SVA-W7: rd_weight sai");
        end else if (rrd_known && flat !== rrd) begin
            if (rst_seen) n_soft_rst0++; else n_soft_hold++;
        end
        // bo nho: dia chi vua ghi moi cycle; quet toan bo moi 4096 cycle
        if (last_wr >= 0) assert (mem_i[last_wr] === rmem[last_wr]) else $error("SVA-W8: mem[%0d] sai", last_wr);
        if (n_checks % 4096 == 0) begin
            n_sweeps++;
            for (int a = 0; a < 1600; a++)
                if (rknown[a]) assert (mem_i[a] === rmem[a]) else $error("SVA-W8: quet: mem[%0d] sai", a);
        end
        rst_seen = 0;
    end

    // reset bat dong bo: xoa ngay
    always @(negedge rst_n) begin
        #1;
        assert (rd_valid === 1'b0 && wr_ptr_i === 11'd0 && kernel_i === 3'd0 && ncin_i === 4'd0)
            else $error("SVA-W9: reset khong xoa rd_valid/wr_ptr/cfg da chot ngay");
    end

    // ---------------- thuoc tinh dong thoi (chi bao ve khi da qua >= 1 canh sach sau reset) ----------------
    logic [1:0] warm;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) warm <= 2'd0;
        else if (warm != 2'd3) warm <= warm + 2'd1;

    assert property (@(posedge clk) (warm != 2'd0) |-> (rd_valid == $past(rd_en)))
        else $error("SVA-W10: rd_valid != rd_en tre 1 cycle");
    assert property (@(posedge clk) disable iff (!rst_n) (frame_start) |=> (wr_ptr_i == 11'd0))
        else $error("SVA-W11: frame_start khong dua wr_ptr ve 0");
endmodule
