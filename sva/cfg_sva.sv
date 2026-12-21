// Checker cho cfg_reg_block v4.0 (Verilator, 2 trang thai).
// Tham chieu viet rieng: thanh ghi kieu int + gia tri dan xuat bang DEM cua so (khong dung cong thuc RTL).
module cfg_sva (
    input logic clk, rst_n,
    input logic [7:0] addr, input logic [31:0] wdata, input logic wen, input logic [31:0] rdata, input logic ren,
    input logic frame_start, soft_reset, busy_in, done_in, cfg_error,
    input logic [2:0] cfg_kernel_size, input logic [1:0] cfg_stride, input logic cfg_pad_mode,
    input logic [7:0] cfg_in_channels, cfg_out_channels,
    input logic [9:0] cfg_in_height, cfg_in_width,
    input logic [4:0] cfg_requant_shift, input logic cfg_relu_bypass, cfg_skip_en, input logic [4:0] cfg_skip_shift,
    input logic [3:0] cfg_num_cin_tiles, cfg_num_cout_tiles,
    input logic [9:0] cfg_out_h, cfg_out_w, input logic [2:0] cfg_pad_top, cfg_pad_left,
    input logic done_i
);
    int K, S, P, ICH, OCH, IH, IW, RQ, RELU, SEN, SSH;
    bit DONE;
    longint n_checks = 0, n_h = 0, n_w = 0, n_err = 0;
    int errs = 0;

    initial begin K = 0; S = 0; P = 0; ICH = 0; OCH = 0; IH = 0; IW = 0; RQ = 0; RELU = 0; SEN = 0; SSH = 0; DONE = 0; end

    function automatic int win(int n, int k, int s, bit same);
        int c = 0;
        for (int y = 0; y < n; y += s) if (same || (y + k <= n)) c++;
        return c;
    endfunction
    function automatic int ptot(int n, int k, int s, int o);
        int t = (o - 1) * s + k - n;
        return t > 0 ? t : 0;
    endfunction
    function automatic bit err_ref();
        return !(K == 1 || K == 3 || K == 5) || !(S == 1 || S == 2) || ICH < 1 || ICH > 64 || OCH < 1 || OCH > 64
               || IH < 1 || IH > 256 || IW < 1 || IW > 256 || (SEN == 1 && SSH > 23);
    endfunction
    function automatic logic [31:0] rd_ref(input logic [7:0] a);
        case (a)
            8'h04: return {29'd0, err_ref(), DONE, busy_in};
            8'h08: return 32'(K) | (32'(S) << 3) | (32'(P) << 5);
            8'h0C: return 32'(ICH) | (32'(OCH) << 8);
            8'h10: return 32'(IH) | (32'(IW) << 10);
            8'h14: return 32'(RQ);
            8'h18: return 32'(RELU) | (32'(SEN) << 1) | (32'(SSH) << 2);
            default: return 32'd0;
        endcase
    endfunction

    wire fs_ref = wen && addr == 8'h00 && wdata[0] && !err_ref();

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            K <= 0; S <= 0; P <= 0; ICH <= 0; OCH <= 0; IH <= 0; IW <= 0; RQ <= 0; RELU <= 0; SEN <= 0; SSH <= 0; DONE <= 0;
        end else begin
            if (wen) begin
                case (addr)
                    8'h08: begin K <= int'(wdata[2:0]); S <= int'(wdata[4:3]); P <= int'(wdata[5]); end
                    8'h0C: begin ICH <= int'(wdata[7:0]); OCH <= int'(wdata[15:8]); end
                    8'h10: begin IH <= int'(wdata[9:0]); IW <= int'(wdata[19:10]); end
                    8'h14: RQ <= int'(wdata[4:0]);
                    8'h18: begin RELU <= int'(wdata[0]); SEN <= int'(wdata[1]); SSH <= int'(wdata[6:2]); end
                    default: ;
                endcase
            end
            if (fs_ref) DONE <= 0; else if (done_in) DONE <= 1;
        end
    end

    // so sanh moi cycle (lay mau truoc canh len: dau ra to hop da on dinh, thanh ghi chua cap nhat)
    always @(posedge clk) begin
        int oh, ow, pth, ptw;
        n_checks++;
        if (cfg_kernel_size !== 3'(K) || cfg_stride !== 2'(S) || cfg_pad_mode !== 1'(P) || cfg_in_channels !== 8'(ICH) ||
            cfg_out_channels !== 8'(OCH) || cfg_in_height !== 10'(IH) || cfg_in_width !== 10'(IW) || cfg_requant_shift !== 5'(RQ) ||
            cfg_relu_bypass !== 1'(RELU) || cfg_skip_en !== 1'(SEN) || cfg_skip_shift !== 5'(SSH)) begin
            errs++; $error("SVA-C1: truong tho sai (REQ-CFG-01/02/09)");
        end
        if (cfg_error !== err_ref()) begin errs++; $error("SVA-C6: cfg_error=%0d, mong doi %0d (REQ-CFG-06) K=%0d S=%0d ic=%0d oc=%0d ih=%0d iw=%0d sen=%0d ss=%0d",
                                                          cfg_error, err_ref(), K, S, ICH, OCH, IH, IW, SEN, SSH); end
        if (frame_start !== fs_ref) begin errs++; $error("SVA-C3: frame_start=%0d (REQ-CFG-03)", frame_start); end
        if (soft_reset !== (wen && addr == 8'h00 && wdata[1] && !busy_in)) begin errs++; $error("SVA-C4: soft_reset=%0d (REQ-CFG-04)", soft_reset); end
        if (rdata !== (ren ? rd_ref(addr) : 32'd0)) begin errs++; $error("SVA-C8: rdata=%h mong doi %h addr=%h ren=%0d (REQ-CFG-05/08/09)", rdata, ren ? rd_ref(addr) : 32'd0, addr, ren); end
        if (done_i !== DONE) begin errs++; $error("SVA-C5: DONE=%0d, mong doi %0d (REQ-CFG-05)", done_i, DONE); end
        if (!err_ref()) begin
            n_err++;
            if (cfg_num_cin_tiles !== 4'((ICH + 7) / 8) || cfg_num_cout_tiles !== 4'((OCH + 7) / 8)) begin
                errs++; $error("SVA-C7: so tile cin=%0d cout=%0d (REQ-CFG-07)", cfg_num_cin_tiles, cfg_num_cout_tiles); end
            if (P == 1 || IH >= K) begin
                n_h++;
                oh = win(IH, K, S, P == 1); pth = (P == 1) ? ptot(IH, K, S, oh) / 2 : 0;
                if (cfg_out_h !== 10'(oh) || cfg_pad_top !== 3'(pth)) begin errs++; $error("SVA-C7: out_h=%0d pad_top=%0d, mong doi %0d %0d (K=%0d S=%0d P=%0d ih=%0d)", cfg_out_h, cfg_pad_top, oh, pth, K, S, P, IH); end
            end
            if (P == 1 || IW >= K) begin
                n_w++;
                ow = win(IW, K, S, P == 1); ptw = (P == 1) ? ptot(IW, K, S, ow) / 2 : 0;
                if (cfg_out_w !== 10'(ow) || cfg_pad_left !== 3'(ptw)) begin errs++; $error("SVA-C7: out_w=%0d pad_left=%0d, mong doi %0d %0d (K=%0d S=%0d P=%0d iw=%0d)", cfg_out_w, cfg_pad_left, ow, ptw, K, S, P, IW); end
            end
        end
    end

    // reset bat dong bo: moi truong ve 0 ngay (REQ-CFG-01, spec 0.5)
    always @(negedge rst_n) begin
        #1;
        if (cfg_kernel_size !== 0 || cfg_stride !== 0 || cfg_pad_mode !== 0 || cfg_in_channels !== 0 || cfg_out_channels !== 0 ||
            cfg_in_height !== 0 || cfg_in_width !== 0 || cfg_requant_shift !== 0 || cfg_relu_bypass !== 0 || cfg_skip_en !== 0 ||
            cfg_skip_shift !== 0 || cfg_error !== 1 || done_i !== 0) begin errs++; $error("SVA-C1: reset khong dua truong ve 0 ngay"); end
    end

    bit rst_hit = 0;     // co xung reset (ke ca xung ngan giua hai canh clock) tu canh len truoc
    always @(negedge rst_n) rst_hit <= 1'b1;
    always @(posedge clk) rst_hit <= 1'b0;

    // thuoc tinh dang assertion (SVA that)
    a_ren0:  assert property (@(posedge clk) !ren |-> rdata == 32'd0) else $error("SVA-C8 ren=0 nhung rdata != 0");
    a_fs:    assert property (@(posedge clk) frame_start |-> (wen && addr == 8'h00 && wdata[0] && !cfg_error)) else $error("SVA-C3 frame_start sai dieu kien");
    a_wen0:  assert property (@(posedge clk) disable iff (!rst_n || rst_hit) !wen |=> $stable({cfg_kernel_size, cfg_stride, cfg_pad_mode, cfg_in_channels, cfg_out_channels, cfg_in_height, cfg_in_width, cfg_requant_shift, cfg_relu_bypass, cfg_skip_en, cfg_skip_shift}))
             else $error("SVA-C2 thanh ghi doi khi wen=0");
    a_done_clr: assert property (@(posedge clk) disable iff (!rst_n || rst_hit) frame_start |=> !done_i) else $error("SVA-C5 frame_start khong xoa DONE");
    a_done_set: assert property (@(posedge clk) disable iff (!rst_n || rst_hit) (done_in && !frame_start) |=> done_i) else $error("SVA-C5 done_in khong dat DONE");
    a_done_hold: assert property (@(posedge clk) disable iff (!rst_n || rst_hit) (!done_in && !frame_start) |=> done_i == $past(done_i)) else $error("SVA-C5 DONE khong giu");
endmodule
