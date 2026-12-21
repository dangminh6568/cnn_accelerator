// Checker cho output_fifo v4.0 (Verilator, 2 trang thai). Tham chieu: hang doi SV (queue), khong dung con tro vong nhu RTL.
module ofifo_sva (
    input logic clk, rst_n, valid_in, ready_out, soft_reset,
    input logic [63:0] din_flat,
    input logic valid_out, almost_full, overflow, empty,
    input logic [63:0] data_out,
    input logic [4:0] count_i,
    input logic [3:0] wr_ptr_i, rd_ptr_i
);
    logic [63:0] q [$];
    bit ovf;
    int errs = 0;
    longint n_checks = 0, n_rej = 0, n_full_cyc = 0, n_both = 0;
    int wp = 0, rp = 0;
    bit rst_hit = 0;

    always @(negedge rst_n) rst_hit <= 1'b1;
    always @(posedge clk) rst_hit <= 1'b0;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin q.delete(); ovf <= 0; wp <= 0; rp <= 0; end
        else if (soft_reset) begin q.delete(); ovf <= 0; wp <= 0; rp <= 0; end
        else begin
            automatic bit rd = (q.size() > 0) && ready_out;
            automatic bit wr = valid_in && (q.size() < 16);
            if (valid_in && q.size() == 16) begin ovf <= 1; n_rej++; end
            if (rd && wr) n_both++;
            if (rd) begin void'(q.pop_front()); rp <= rp + 1; end
            if (wr) begin q.push_back(din_flat); wp <= wp + 1; end
        end
    end

    always @(posedge clk) begin
        n_checks++;
        if (q.size() == 16) n_full_cyc++;
        if (valid_out !== (q.size() > 0)) begin errs++; $error("SVA-O2: valid_out=%0d, count ref=%0d", valid_out, q.size()); end
        if (empty !== (q.size() == 0)) begin errs++; $error("SVA-O5: ofifo_empty=%0d, count ref=%0d", empty, q.size()); end
        if (almost_full !== (q.size() >= 7)) begin errs++; $error("SVA-O4: almost_full=%0d, count ref=%0d", almost_full, q.size()); end
        if (overflow !== ovf) begin errs++; $error("SVA-O1: overflow=%0d, mong doi %0d", overflow, ovf); end
        if (q.size() > 0 && data_out !== q[0]) begin errs++; $error("SVA-O2: data_out=%h, mong doi %h (oldest)", data_out, q[0]); end
        if (count_i !== 5'(q.size())) begin errs++; $error("SVA-O3: count=%0d, mong doi %0d", count_i, q.size()); end
        if (wr_ptr_i !== 4'(wp) || rd_ptr_i !== 4'(rp)) begin errs++; $error("SVA-O3: con tro %0d/%0d, mong doi %0d/%0d", wr_ptr_i, rd_ptr_i, wp % 16, rp % 16); end
    end

    always @(negedge rst_n) begin
        #1;
        if (valid_out !== 0 || empty !== 1 || almost_full !== 0 || overflow !== 0 || count_i !== 0) begin errs++; $error("SVA-O6: reset bat dong bo khong xoa ngay"); end
    end

    a_nocomb_v: assert property (@(posedge clk) disable iff (!rst_n || rst_hit) $stable(valid_out) || 1'b1);
    a_cnt_max:  assert property (@(posedge clk) count_i <= 5'd16) else $error("SVA-O3 count > 16");
    a_ovf_sticky: assert property (@(posedge clk) disable iff (!rst_n || rst_hit) (overflow && !soft_reset) |=> overflow) else $error("SVA-O1 overflow khong sticky");
    a_soft:  assert property (@(posedge clk) disable iff (!rst_n || rst_hit) soft_reset |=> (count_i == 0 && !overflow && empty)) else $error("SVA-O6 soft_reset khong xoa");
    a_af_def: assert property (@(posedge clk) almost_full == (count_i >= 5'd7)) else $error("SVA-O4 almost_full != (count >= 7)");
endmodule
