// Checker cho skip_mem v4.0 (Verilator, 2 trang thai).
// Tham chieu viet rieng: bo nho + co "da nap" + 2 con tro (int), khong dung lai cau truc RTL.
module skip_sva (
    input logic clk, rst_n, frame_start, valid_in, ready_in,
    input logic [63:0] data_in,
    input logic last_in, load_done, rd_en, rd_valid,
    input logic signed [7:0] rd_skip [7:0],
    // tang trong
    input logic [10:0] wr_ptr_i,
    input logic [10:0] rd_ptr_i,
    input logic [63:0] mem_i [2047:0]
);
    logic [63:0] rmem   [2048];
    bit          rknown [2048];
    int          wptr, rptr;
    bit          rrv;
    logic [63:0] rrd;
    bit          rrd_known;
    int          last_wr;

    initial begin
        for (int a = 0; a < 2048; a++) begin rmem[a] = '0; rknown[a] = 0; end
        wptr = 0; rptr = 0; rrv = 0; rrd = '0; rrd_known = 1; last_wr = -1;
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            wptr <= 0; rptr <= 0; rrv <= 0; rrd <= '0; rrd_known <= 1; last_wr <= -1;
        end else begin
            rrv <= rd_en;
            if (rd_en) begin
                if (rknown[rptr]) begin rrd <= rmem[rptr]; rrd_known <= 1; end
                else              rrd_known <= 0;
            end
            last_wr <= -1;
            if (valid_in) begin
                rmem[wptr]   <= data_in;
                rknown[wptr] <= 1;
                last_wr      <= wptr;
            end
            if (frame_start)    wptr <= 0;
            else if (valid_in)  wptr <= last_in ? 0 : ((wptr + 1) % 2048);
            if (frame_start)    rptr <= 0;
            else if (rd_en)     rptr <= (rptr + 1) % 2048;
        end
    end

    longint unsigned n_soft_hold = 0, n_soft_rst0 = 0, n_checks = 0, n_sweeps = 0;
    bit rst_seen = 0;
    always @(negedge rst_n) rst_seen = 1;

    logic [63:0] flat;
    always @(negedge clk) begin
        #1;
        n_checks++;
        assert (ready_in === 1'b1) else $error("SVA-S1: ready_in != 1");
        assert (load_done === (valid_in && last_in)) else $error("SVA-S3: load_done sai");
        assert (rd_valid === rrv) else $error("SVA-S4: rd_valid=%0b, mong doi %0b", rd_valid, rrv);
        assert (int'(wr_ptr_i) === wptr) else $error("SVA-S5: wr_ptr=%0d, mong doi %0d", wr_ptr_i, wptr);
        assert (int'(rd_ptr_i) === rptr) else $error("SVA-S6: rd_ptr=%0d, mong doi %0d", rd_ptr_i, rptr);
        for (int j = 0; j < 8; j++) flat[j*8 +: 8] = rd_skip[j];
        if (rrv) begin
            if (rrd_known) assert (flat === rrd) else $error("SVA-S7: rd_skip sai");
        end else if (rrd_known && flat !== rrd) begin
            if (rst_seen) n_soft_rst0++; else n_soft_hold++;
        end
        if (last_wr >= 0) assert (mem_i[last_wr] === rmem[last_wr]) else $error("SVA-S8: mem[%0d] sai", last_wr);
        if (n_checks % 4096 == 0) begin
            n_sweeps++;
            for (int a = 0; a < 2048; a++)
                if (rknown[a]) assert (mem_i[a] === rmem[a]) else $error("SVA-S8: quet: mem[%0d] sai", a);
        end
        rst_seen = 0;
    end

    always @(negedge rst_n) begin
        #1;
        assert (rd_valid === 1'b0 && wr_ptr_i === 11'd0 && rd_ptr_i === 11'd0)
            else $error("SVA-S9: reset khong xoa rd_valid/wr_ptr/rd_ptr ngay");
    end

    logic [1:0] warm;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) warm <= 2'd0;
        else if (warm != 2'd3) warm <= warm + 2'd1;

    assert property (@(posedge clk) (warm != 2'd0) |-> (rd_valid == $past(rd_en)))
        else $error("SVA-S10: rd_valid != rd_en tre 1 cycle");
    assert property (@(posedge clk) disable iff (!rst_n) (frame_start) |=> (wr_ptr_i == 11'd0 && rd_ptr_i == 11'd0))
        else $error("SVA-S11: frame_start khong dua wr_ptr/rd_ptr ve 0");
endmodule
