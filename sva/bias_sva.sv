// Checker cho bias_mem v4.0 (Verilator, 2 trang thai).
// Mo hinh tham chieu viet rieng (khong dung lai cau truc RTL): bo nho + co "da nap" + con tro, tinh bang int.
// So sanh o negedge clk + 1 time unit (RTL va tham chieu da on dinh; tin hieu to hop dung dau vao hien tai).
module bias_sva (
    input logic clk,
    input logic rst_n,
    input logic frame_start,
    input logic valid_in,
    input logic ready_in,
    input logic signed [31:0] data_in,
    input logic last_in,
    input logic load_done,
    input logic rd_en,
    input logic [5:0] rd_base,
    input logic rd_valid,
    input logic signed [31:0] rd_bias [7:0],
    // tang trong
    input logic [5:0] wr_ptr_i,
    input logic signed [31:0] mem_i [63:0]
);
    // ---------------- tham chieu ----------------
    logic signed [31:0] rmem   [64];
    bit                 rknown [64];
    int                 rptr;
    bit                 rrv;
    logic signed [31:0] rrb    [8];
    bit                 rrbk   [8];

    initial begin
        for (int a = 0; a < 64; a++) begin rmem[a] = 0; rknown[a] = 0; end
        rptr = 0; rrv = 0;
        for (int i = 0; i < 8; i++) begin rrb[i] = 0; rrbk[i] = 1; end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rptr <= 0;
            rrv  <= 0;
            for (int i = 0; i < 8; i++) begin rrb[i] <= 0; rrbk[i] <= 1; end
        end else begin
            rrv <= rd_en;
            if (rd_en) begin
                for (int i = 0; i < 8; i++) begin
                    if ((int'(rd_base) + i) < 64 && rknown[int'(rd_base) + i]) begin
                        rrb[i]  <= rmem[int'(rd_base) + i];
                        rrbk[i] <= 1;
                    end else begin
                        rrbk[i] <= 0;
                    end
                end
            end
            if (valid_in) begin
                rmem[rptr]   <= data_in;
                rknown[rptr] <= 1;
            end
            if (frame_start)    rptr <= 0;
            else if (valid_in)  rptr <= last_in ? 0 : ((rptr + 1) % 64);
        end
    end

    longint unsigned n_soft_hold = 0;
    longint unsigned n_soft_rst0 = 0;
    longint unsigned n_checks    = 0;
    bit rst_seen = 0;
    always @(negedge rst_n) rst_seen = 1;

    // ---------------- so sanh tung cycle ----------------
    always @(negedge clk) begin
        #1;
        n_checks++;
        // to hop
        assert (ready_in === 1'b1) else $error("SVA-B1: ready_in != 1");
        assert (load_done === (valid_in && last_in)) else $error("SVA-B3: load_done sai");
        // thanh ghi
        assert (rd_valid === rrv) else $error("SVA-B4: rd_valid=%0b, mong doi %0b", rd_valid, rrv);
        assert (wr_ptr_i === 6'(rptr)) else $error("SVA-B2: wr_ptr=%0d, mong doi %0d", wr_ptr_i, rptr);
        for (int i = 0; i < 8; i++) begin
            if (rrv) begin
                if (rrbk[i]) assert (rd_bias[i] === rrb[i])
                    else $error("SVA-B5: rd_bias[%0d]=%0d, mong doi %0d", i, rd_bias[i], rrb[i]);
            end else begin
                if (rrbk[i] && rd_bias[i] !== rrb[i]) begin
                    if (rst_seen) n_soft_rst0++; else n_soft_hold++;
                end
            end
        end
        for (int a = 0; a < 64; a++)
            if (rknown[a]) assert (mem_i[a] === rmem[a])
                else $error("SVA-B6: bias_reg[%0d]=%0d, mong doi %0d", a, mem_i[a], rmem[a]);
        rst_seen = 0;
    end

    // reset bat dong bo: xoa ngay
    always @(negedge rst_n) begin
        #1;
        assert (rd_valid === 1'b0 && wr_ptr_i === 6'd0) else $error("SVA-B7: reset khong xoa rd_valid/wr_ptr ngay");
    end

    // ---------------- thuoc tinh dong thoi (chi bao ve khi da qua >= 1 canh sach sau reset) ----------------
    logic [1:0] warm;
    always_ff @(posedge clk or negedge rst_n)
        if (!rst_n) warm <= 2'd0;
        else if (warm != 2'd3) warm <= warm + 2'd1;

    assert property (@(posedge clk) (warm != 2'd0) |-> (rd_valid == $past(rd_en)))
        else $error("SVA-B8: rd_valid != rd_en tre 1 cycle");
    assert property (@(posedge clk) disable iff (!rst_n) (frame_start) |=> (wr_ptr_i == 6'd0))
        else $error("SVA-B9: frame_start khong dua wr_ptr ve 0");
endmodule
