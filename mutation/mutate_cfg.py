#!/usr/bin/env python3
"""Mutation testing viet tay cho cfg_reg_block v4.0 (moi mutant sua DUNG 1 cho; old phai xuat hien dung 1 lan).
  python3 mutate_cfg.py all|name1,name2 [cocotb|sva|all]      ho tro RESF=<file ket qua>, NR=<N_RAND>, NC=<so cycle SV>
Ket qua moi mutant: KILLED | SOFT (chi kiem mem) | SURVIVED | COMPILE_ERR.
Cot: cocotb (day du), port (cocotb chi nhin cong), sva (Verilator)."""
import json, os, re, subprocess, sys, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RTL = f"{ROOT}/rtl/cfg_reg_block.sv"
WORK = f"{ROOT}/build/muts"
TB = f"{ROOT}/tb/cfg_reg_block"
SRC = open(RTL).read()

M = []
def mut(name, reps, note="", equiv=None):
    M.append((name, reps, note, equiv))

R = lambda a, b: [(a, b)]
# ---- dia chi
for nm, old in (("CTRL", "CTRL        = 8'h00"), ("STATUS", "STATUS      = 8'h04"), ("CFG0", "LAYER_CFG0  = 8'h08"), ("CFG1", "LAYER_CFG1  = 8'h0c"),
                ("CFG2", "LAYER_CFG2  = 8'h10"), ("REQ", "REQUANT_CFG = 8'h14"), ("POST", "POST_CFG    = 8'h18")):
    mut(f"addr_{nm}_plus1", R(old, old[:-4] + "8'h" + format(int(old[-2:], 16) + 1, "02x")), f"dia chi {nm} +1")
mut("addr_cfg1_cfg2_swap", [("LAYER_CFG1  = 8'h0c", "LAYER_CFG1  = 8'h10"), ("LAYER_CFG2  = 8'h10", "LAYER_CFG2  = 8'h0c")], "doi dia chi CFG1 / CFG2")
mut("wr_alias_bit7", R("unique case (addr)\n                LAYER_CFG0: begin", "unique case ({1'b0, addr[6:0]})\n                LAYER_CFG0: begin"), "ghi: bo bit 7 dia chi (alias 0x88)")
mut("rd_alias_bit7", R("unique case (addr)\n                CTRL:        rdata", "unique case ({1'b0, addr[6:0]})\n                CTRL:        rdata"), "doc: bo bit 7 dia chi")
mut("wr_alias_low2", R("unique case (addr)\n                LAYER_CFG0: begin", "unique case ({addr[7:2], 2'b00})\n                LAYER_CFG0: begin"), "ghi: bo 2 bit thap dia chi (alias 0x09..0x0B)")
mut("rd_alias_low2", R("unique case (addr)\n                CTRL:        rdata", "unique case ({addr[7:2], 2'b00})\n                CTRL:        rdata"), "doc: bo 2 bit thap dia chi")
mut("wr_unmapped_alias", R("default: ;", "default: if (addr == 8'h1c) requant_shift <= wdata[4:0];"), "dia chi la 0x1C ghi vao REQUANT")
# ---- cat bit khi ghi
for nm, a, b in (("K", "kernel_size <= wdata[2:0];", "kernel_size <= wdata[3:1];"), ("stride", "stride      <= wdata[4:3];", "stride      <= wdata[5:4];"),
                 ("pad", "pad_mode    <= wdata[5];", "pad_mode    <= wdata[4];"), ("inch", "in_channels  <= wdata[7:0];", "in_channels  <= wdata[8:1];"),
                 ("outch", "out_channels <= wdata[15:8];", "out_channels <= wdata[14:7];"), ("inh", "in_height <= wdata[DIM_W-1:0];", "in_height <= wdata[DIM_W:1];"),
                 ("inw", "in_width  <= wdata[10+DIM_W-1:10];", "in_width  <= wdata[9+DIM_W-1:9];"),
                 ("rq", "requant_shift <= wdata[4:0];", "requant_shift <= wdata[5:1];"), ("relu", "relu_bypass <= wdata[0];", "relu_bypass <= wdata[1];"),
                 ("skip_en", "skip_en     <= wdata[1];", "skip_en     <= wdata[0];"), ("skip_shift", "skip_shift  <= wdata[6:2];", "skip_shift  <= wdata[5:1];")):
    mut(f"wbits_{nm}", R(a, b), f"{nm}: cat sai bit khi ghi")
mut("wbits_inch_msb_lost", R("in_channels  <= wdata[7:0];", "in_channels  <= {1'b0, wdata[6:0]};"), "in_channels mat bit 7")
mut("wbits_inh_msb_lost", R("in_height <= wdata[DIM_W-1:0];", "in_height <= {1'b0, wdata[DIM_W-2:0]};"), "in_height mat bit 9")
mut("wbits_inw_msb_lost", R("in_width  <= wdata[10+DIM_W-1:10];", "in_width  <= {1'b0, wdata[10+DIM_W-2:10]};"), "in_width mat bit 19")
mut("wbits_ch_swap", [("in_channels  <= wdata[7:0];", "in_channels  <= wdata[15:8];"), ("out_channels <= wdata[15:8];", "out_channels <= wdata[7:0];")], "doi in/out channels")
mut("wbits_hw_swap", [("in_height <= wdata[DIM_W-1:0];", "in_height <= wdata[10+DIM_W-1:10];"), ("in_width  <= wdata[10+DIM_W-1:10];", "in_width  <= wdata[DIM_W-1:0];")], "doi in_height / in_width")
mut("wbits_requant_6bit", R("requant_shift <= wdata[4:0];", "requant_shift <= {1'b0, wdata[3:0]};"), "requant_shift mat bit 4")
# ---- reset
for f in ("kernel_size", "stride", "pad_mode", "in_channels", "out_channels", "in_height", "in_width", "requant_shift", "relu_bypass", "skip_en", "skip_shift"):
    sp = " " * (14 - len(f))
    old = f"            {f}{sp}<= '0;"
    mut(f"rst_none_{f}", R(old, ""), f"reset khong xoa {f}")
mut("rst_val_pad", R("pad_mode      <= '0;", "pad_mode      <= '1;"), "reset pad_mode = 1")
mut("rst_val_relu", R("relu_bypass   <= '0;", "relu_bypass   <= '1;"), "reset relu_bypass = 1")
mut("rst_val_skip_en", R("skip_en       <= '0;", "skip_en       <= '1;"), "reset skip_en = 1")
mut("rst_val_stride", R("stride        <= '0;", "stride        <= 2'd1;"), "reset stride = 1")
mut("rst_val_kernel", R("kernel_size   <= '0;", "kernel_size   <= 3'd3;"), "reset kernel_size = 3")
mut("rst_sync_main", R("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n) begin\n            kernel_size", "always_ff @(posedge clk) begin\n        if (!rst_n) begin\n            kernel_size"), "reset dong bo cho thanh ghi cau hinh")
mut("rst_sync_done", R("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n)\n            done <= 1'b0;", "always_ff @(posedge clk) begin\n        if (!rst_n)\n            done <= 1'b0;"), "reset dong bo cho DONE")
mut("rst_none_done", R("if (!rst_n)\n            done <= 1'b0;\n        else if (frame_start)", "if (1'b0)\n            done <= 1'b0;\n        else if (frame_start)"), "reset khong xoa DONE")
mut("rst_val_done", R("if (!rst_n)\n            done <= 1'b0;", "if (!rst_n)\n            done <= 1'b1;"), "reset DONE = 1")
# ---- wen
mut("wen_ignored", R("end else if (wen) begin\n            unique case (addr)", "end else begin\n            unique case (addr)"), "ghi bat chap wen")
mut("wen_or_ren", R("end else if (wen) begin\n            unique case (addr)", "end else if (wen || ren) begin\n            unique case (addr)"), "ghi khi ren")
mut("wr_gated_busy", R("end else if (wen) begin\n            unique case (addr)", "end else if (wen && !busy_in) begin\n            unique case (addr)"), "chan ghi cau hinh khi busy (sua OI-04)", equiv="contract")
# ---- cfg_error
mut("err_K2_ok", R("kernel_size == 3'd3 || kernel_size == 3'd5)", "kernel_size == 3'd3 || kernel_size == 3'd5 || kernel_size == 3'd2)"), "K=2 hop le")
mut("err_K7_ok", R("kernel_size == 3'd3 || kernel_size == 3'd5)", "kernel_size == 3'd3 || kernel_size == 3'd5 || kernel_size == 3'd7)"), "K=7 hop le")
mut("err_K0_ok", R("kernel_size == 3'd3 || kernel_size == 3'd5)", "kernel_size == 3'd3 || kernel_size == 3'd5 || kernel_size == 3'd0)"), "K=0 hop le")
mut("err_K5_bad", R("kernel_size == 3'd3 || kernel_size == 3'd5)", "kernel_size == 3'd3)"), "K=5 bi coi la loi")
mut("err_K1_bad", R("(kernel_size == 3'd1 || kernel_size == 3'd3", "(kernel_size == 3'd3"), "K=1 bi coi la loi")
mut("err_stride0_ok", R("stride == 2'd1 || stride == 2'd2)", "stride == 2'd1 || stride == 2'd2 || stride == 2'd0)"), "stride=0 hop le")
mut("err_stride3_ok", R("stride == 2'd1 || stride == 2'd2)", "stride == 2'd1 || stride == 2'd2 || stride == 2'd3)"), "stride=3 hop le")
mut("err_stride2_bad", R("(stride == 2'd1 || stride == 2'd2)", "(stride == 2'd1)"), "stride=2 la loi")
mut("err_inch0_ok", R("(in_channels  == 8'd0) ||", "1'b0 ||"), "in_channels = 0 hop le")
mut("err_inch_ge", R("(in_channels  > MAX_CIN[7:0])", "(in_channels  >= MAX_CIN[7:0])"), "in_channels = 64 la loi")
mut("err_inch_65ok", R("(in_channels  > MAX_CIN[7:0])", "(in_channels  > MAX_CIN[7:0] + 8'd1)"), "in_channels = 65 hop le")
mut("err_inch_nomax", R("|| (in_channels  > MAX_CIN[7:0])", ""), "khong kiem in_channels > 64")
mut("err_outch0_ok", R("(out_channels == 8'd0) ||", "1'b0 ||"), "out_channels = 0 hop le")
mut("err_outch_ge", R("(out_channels > MAX_COUT[7:0])", "(out_channels >= MAX_COUT[7:0])"), "out_channels = 64 la loi")
mut("err_outch_65ok", R("(out_channels > MAX_COUT[7:0])", "(out_channels > MAX_COUT[7:0] + 8'd1)"), "out_channels = 65 hop le")
mut("err_outch_nomax", R("|| (out_channels > MAX_COUT[7:0])", ""), "khong kiem out_channels > 64")
mut("err_inh0_ok", R("(in_height == '0) ||", "1'b0 ||"), "in_height = 0 hop le")
mut("err_inh_ge", R("(in_height > MAX_DIM)", "(in_height >= MAX_DIM)"), "in_height = 256 la loi")
mut("err_inh_257ok", R("(in_height > MAX_DIM)", "(in_height > MAX_DIM + 1)"), "in_height = 257 hop le")
mut("err_inh_nomax", R("|| (in_height > MAX_DIM)", ""), "khong kiem in_height > 256")
mut("err_inw0_ok", R("(in_width  == '0) ||", "1'b0 ||"), "in_width = 0 hop le")
mut("err_inw_ge", R("(in_width  > MAX_DIM)", "(in_width  >= MAX_DIM)"), "in_width = 256 la loi")
mut("err_inw_257ok", R("(in_width  > MAX_DIM)", "(in_width  > MAX_DIM + 1)"), "in_width = 257 hop le")
mut("err_inw_nomax", R("|| (in_width  > MAX_DIM)", ""), "khong kiem in_width > 256")
mut("err_skip_nogate", R("(skip_en && (skip_shift > 5'd23))", "(skip_shift > 5'd23)"), "skip_shift > 23 la loi ca khi skip_en = 0")
mut("err_skip_ge", R("(skip_shift > 5'd23)", "(skip_shift >= 5'd23)"), "skip_shift = 23 la loi")
mut("err_skip_24ok", R("(skip_shift > 5'd23)", "(skip_shift > 5'd24)"), "skip_shift = 24 hop le")
mut("err_skip_none", R(" ||\n        (skip_en && (skip_shift > 5'd23));", ";"), "khong kiem skip_shift")
# ---- frame_start / soft_reset
mut("fs_no_err", R("&& wdata[0] && !cfg_error;", "&& wdata[0];"), "START khong bi chan boi cfg_error")
mut("fs_wdata1", R("(addr == CTRL) && wdata[0] && !cfg_error;", "(addr == CTRL) && wdata[1] && !cfg_error;"), "START dung wdata[1]")
mut("fs_no_wen", R("assign frame_start = wen && (addr == CTRL)", "assign frame_start = (addr == CTRL)"), "START khong can wen")
mut("fs_alias", R("assign frame_start = wen && (addr == CTRL)", "assign frame_start = wen && (addr[7:2] == 6'd0)"), "START alias dia chi 0..3")
mut("fs_no_wdata0", R("&& wdata[0] && !cfg_error;", "&& !cfg_error;"), "START khong can wdata[0]")
mut("fs_gated_busy", R("&& wdata[0] && !cfg_error;", "&& wdata[0] && !cfg_error && !busy_in;"), "chan START khi busy (sua OI-03)", equiv="contract")
mut("soft_no_busy", R("wdata[1] && !busy_in;", "wdata[1];"), "SOFT_RESET khong bi chan boi busy")
mut("soft_busy_inv", R("wdata[1] && !busy_in;", "wdata[1] && busy_in;"), "SOFT_RESET chi khi busy")
mut("soft_gated_err", R("wdata[1] && !busy_in;", "wdata[1] && !busy_in && !cfg_error;"), "SOFT_RESET bi chan boi cfg_error")
mut("soft_wdata0", R("(addr == CTRL) && wdata[1] && !busy_in;", "(addr == CTRL) && wdata[0] && !busy_in;"), "SOFT_RESET dung wdata[0]")
mut("soft_no_wen", R("assign soft_reset  = wen && (addr == CTRL)", "assign soft_reset  = (addr == CTRL)"), "SOFT_RESET khong can wen")
mut("soft_alias", R("assign soft_reset  = wen && (addr == CTRL)", "assign soft_reset  = wen && (addr[7:2] == 6'd0)"), "SOFT_RESET alias dia chi 0..3")
# ---- DONE
mut("done_prio_swap", R("else if (frame_start)\n            done <= 1'b0;\n        else if (done_in)\n            done <= 1'b1;", "else if (done_in)\n            done <= 1'b1;\n        else if (frame_start)\n            done <= 1'b0;"), "doi uu tien done_in / frame_start")
mut("done_never_cleared", R("else if (frame_start)\n            done <= 1'b0;", "else if (1'b0)\n            done <= 1'b0;"), "frame_start khong xoa DONE")
mut("done_cleared_soft", R("else if (frame_start)\n            done <= 1'b0;", "else if (frame_start || soft_reset)\n            done <= 1'b0;"), "SOFT_RESET xoa DONE")
mut("done_cleared_raw_start", R("else if (frame_start)\n            done <= 1'b0;", "else if (wen && addr == CTRL && wdata[0])\n            done <= 1'b0;"), "START loi cung xoa DONE")
mut("done_not_sticky", R("else if (done_in)\n            done <= 1'b1;", "else\n            done <= done_in;"), "DONE khong giu")
mut("done_set_busy", R("else if (done_in)\n            done <= 1'b1;", "else if (done_in || busy_in)\n            done <= 1'b1;"), "busy_in cung dat DONE")
mut("done_clr_any_ctrl", R("else if (frame_start)\n            done <= 1'b0;", "else if (wen && addr == CTRL)\n            done <= 1'b0;"), "moi ghi CTRL xoa DONE")
# ---- rdata
mut("rd_status_swap1", R("{29'd0, cfg_error, done, busy_in}", "{29'd0, done, cfg_error, busy_in}"), "STATUS doi ERROR/DONE")
mut("rd_status_swap2", R("{29'd0, cfg_error, done, busy_in}", "{29'd0, cfg_error, busy_in, done}"), "STATUS doi DONE/BUSY")
mut("rd_status_noerr", R("{29'd0, cfg_error, done, busy_in}", "{29'd0, 1'b0, done, busy_in}"), "STATUS thieu ERROR")
mut("rd_status_busy_inv", R("{29'd0, cfg_error, done, busy_in}", "{29'd0, cfg_error, done, ~busy_in}"), "STATUS busy dao")
mut("rd_no_ren", R("if (ren) begin", "if (1'b1) begin"), "rdata khong can ren")
mut("rd_cfg0_swap", R("{26'd0, pad_mode, stride, kernel_size}", "{26'd0, stride, pad_mode, kernel_size}"), "CFG0 doi stride/pad")
mut("rd_cfg1_swap", R("{16'd0, out_channels, in_channels}", "{16'd0, in_channels, out_channels}"), "CFG1 doi kenh")
mut("rd_cfg2_swap", R("in_width, in_height};", "in_height, in_width};"), "CFG2 doi h/w")
mut("rd_post_swap", R("{25'd0, skip_shift, skip_en, relu_bypass}", "{25'd0, skip_shift, relu_bypass, skip_en}"), "POST doi relu/skip_en")
mut("rd_ctrl_nonzero", R("CTRL:        rdata = '0;", "CTRL:        rdata = {31'd0, done};"), "doc CTRL khac 0")
mut("rd_default_ones", R("default:     rdata = 32'd0;", "default:     rdata = 32'hFFFFFFFF;"), "dia chi la doc ra toan 1")
mut("rd_unused_cfg1", R("{16'd0, out_channels, in_channels}", "{16'd1, out_channels, in_channels}"), "CFG1 bit 16 khong dung = 1")
mut("rd_unused_req", R("{27'd0, requant_shift}", "{27'd1, requant_shift}"), "REQ bit 5 khong dung = 1")
mut("rd_unused_post", R("{25'd0, skip_shift, skip_en, relu_bypass}", "{25'd1, skip_shift, skip_en, relu_bypass}"), "POST bit 7 khong dung = 1")
# ---- dan xuat
mut("out_hv_s2_no_plus1", R("out_h_valid = ((in_height - kernel_size) >> 1) + 1'b1;", "out_h_valid = ((in_height - kernel_size) >> 1);"), "VALID s2: thieu +1 (h)")
mut("out_wv_s2_no_plus1", R("out_w_valid = ((in_width  - kernel_size) >> 1) + 1'b1;", "out_w_valid = ((in_width  - kernel_size) >> 1);"), "VALID s2: thieu +1 (w)")
mut("out_hv_s1_no_plus1", R("out_h_valid = (in_height - kernel_size) + 1'b1;", "out_h_valid = (in_height - kernel_size);"), "VALID s1: thieu +1 (h)")
mut("out_wv_s1_no_plus1", R("out_w_valid = (in_width  - kernel_size) + 1'b1;", "out_w_valid = (in_width  - kernel_size);"), "VALID s1: thieu +1 (w)")
mut("out_wv_uses_h", R("out_w_valid = (in_width  - kernel_size) + 1'b1;", "out_w_valid = (in_height - kernel_size) + 1'b1;"), "VALID s1: out_w dung in_height")
mut("out_hv_s2_noshift", R("out_h_valid = ((in_height - kernel_size) >> 1) + 1'b1;", "out_h_valid = (in_height - kernel_size) + 1'b1;"), "VALID s2: khong chia 2 (h)")
mut("out_hs_floor", R("out_h_same = (in_height + 1'b1) >> 1;", "out_h_same = in_height >> 1;"), "SAME s2: floor thay ceil (h)")
mut("out_ws_floor", R("out_w_same = (in_width  + 1'b1) >> 1;", "out_w_same = in_width  >> 1;"), "SAME s2: floor thay ceil (w)")
mut("out_hs_s1_minus1", R("out_h_same = in_height;", "out_h_same = in_height - 1'b1;"), "SAME s1: out_h = in - 1")
mut("out_ws_s1_plus1", R("out_w_same = in_width;", "out_w_same = in_width + 1'b1;"), "SAME s1: out_w = in + 1")
mut("out_h_mode_inv", R("cfg_out_h = pad_mode ? out_h_same : out_h_valid;", "cfg_out_h = pad_mode ? out_h_valid : out_h_same;"), "out_h doi che do pad")
mut("out_w_mode_inv", R("cfg_out_w = pad_mode ? out_w_same : out_w_valid;", "cfg_out_w = pad_mode ? out_w_valid : out_w_same;"), "out_w doi che do pad")
mut("pad_h_scaled_s1", R(": ({1'b0, cfg_out_h} - 1'b1);", ": {1'b0, cfg_out_h};"), "pad_h: (out-1) thanh out (s1)")
mut("pad_w_scaled_s1", R(": ({1'b0, cfg_out_w} - 1'b1);", ": {1'b0, cfg_out_w};"), "pad_w: (out-1) thanh out (s1)")
mut("pad_h_scaled_s2_noshift", R("(stride == 2'd2) ? ({1'b0, cfg_out_h} - 1'b1) << 1\n", "(stride == 2'd2) ? ({1'b0, cfg_out_h} - 1'b1)\n"), "pad_h: thieu nhan stride 2")
mut("pad_w_scaled_s2_noshift", R("(stride == 2'd2) ? ({1'b0, cfg_out_w} - 1'b1) << 1\n", "(stride == 2'd2) ? ({1'b0, cfg_out_w} - 1'b1)\n"), "pad_w: thieu nhan stride 2")
mut("pad_h_ge", R("(out_h_m1_scaled + kernel_size > in_height)", "(out_h_m1_scaled + kernel_size >= in_height)"), "pad_h: >= thay >", equiv="structural")
mut("pad_h_plus1", R("(out_h_m1_scaled + kernel_size - in_height) : '0;", "(out_h_m1_scaled + kernel_size - in_height + 1'b1) : '0;"), "pad_total_h + 1")
mut("pad_w_minus1", R("(out_w_m1_scaled + kernel_size - in_width) : '0;", "(out_w_m1_scaled + kernel_size - in_width - 1'b1) : '0;"), "pad_total_w - 1")
mut("pad_top_ceil", R("(pad_total_h >> 1) : 3'd0;", "((pad_total_h + 1'b1) >> 1) : 3'd0;"), "pad_top lam tron len")
mut("pad_left_ceil", R("(pad_total_w >> 1) : 3'd0;", "((pad_total_w + 1'b1) >> 1) : 3'd0;"), "pad_left lam tron len")
mut("pad_top_nohalf", R("(pad_total_h >> 1) : 3'd0;", "pad_total_h : 3'd0;"), "pad_top = pad_total")
mut("pad_left_uses_h", R("(pad_total_w >> 1) : 3'd0;", "(pad_total_h >> 1) : 3'd0;"), "pad_left dung pad_total_h")
mut("pad_top_valid_ungated", R("cfg_pad_top  = pad_mode ? (pad_total_h >> 1) : 3'd0;", "cfg_pad_top  = (pad_total_h >> 1);"), "pad_top khong chan theo pad_mode", equiv="structural")
mut("pad_left_valid_ungated", R("cfg_pad_left = pad_mode ? (pad_total_w >> 1) : 3'd0;", "cfg_pad_left = (pad_total_w >> 1);"), "pad_left khong chan theo pad_mode", equiv="structural")
mut("pad_top_mode_inv", R("cfg_pad_top  = pad_mode ? (pad_total_h >> 1) : 3'd0;", "cfg_pad_top  = pad_mode ? 3'd0 : (pad_total_h >> 1);"), "pad_top dao che do")
mut("tiles_cin_floor", R("4'((in_channels  + (CIN_TILE[7:0]  - 1)) / CIN_TILE[7:0])", "4'(in_channels / CIN_TILE[7:0])"), "num_cin_tiles: floor")
mut("tiles_cout_floor", R("4'((out_channels + (COUT_TILE[7:0] - 1)) / COUT_TILE[7:0])", "4'(out_channels / COUT_TILE[7:0])"), "num_cout_tiles: floor")
mut("tiles_cin_3bit", R("4'((in_channels  + (CIN_TILE[7:0]  - 1)) / CIN_TILE[7:0])", "4'(3'((in_channels  + (CIN_TILE[7:0]  - 1)) / CIN_TILE[7:0]))"), "num_cin_tiles 3 bit (8 -> 0)")
mut("tiles_cout_3bit", R("4'((out_channels + (COUT_TILE[7:0] - 1)) / COUT_TILE[7:0])", "4'(3'((out_channels + (COUT_TILE[7:0] - 1)) / COUT_TILE[7:0]))"), "num_cout_tiles 3 bit (8 -> 0)")
mut("tiles_cin_plus8", R("(in_channels  + (CIN_TILE[7:0]  - 1))", "(in_channels  + CIN_TILE[7:0])"), "num_cin_tiles: cong 8 thay vi 7")
mut("tiles_cout_uses_in", R("4'((out_channels + (COUT_TILE[7:0] - 1)) / COUT_TILE[7:0])", "4'((in_channels  + (COUT_TILE[7:0] - 1)) / COUT_TILE[7:0])"), "num_cout_tiles dung in_channels")
mut("port_rq_skip", R("assign cfg_requant_shift = requant_shift;", "assign cfg_requant_shift = skip_shift;"), "cfg_requant_shift noi nham skip_shift")
mut("port_relu_skip", R("assign cfg_relu_bypass   = relu_bypass;", "assign cfg_relu_bypass   = skip_en;"), "cfg_relu_bypass noi nham skip_en")
mut("port_skip_relu", R("assign cfg_skip_en       = skip_en;", "assign cfg_skip_en       = relu_bypass;"), "cfg_skip_en noi nham relu_bypass")
mut("port_stride_bit", R("assign cfg_stride        = stride;", "assign cfg_stride        = {1'b0, stride[0]};"), "cfg_stride mat bit 1")
mut("port_inch_msb", R("assign cfg_in_channels   = in_channels;", "assign cfg_in_channels   = {1'b0, in_channels[6:0]};"), "cfg_in_channels mat bit 7")
NAMES = [m[0] for m in M]


def make(name):
    _, reps, note, equiv = next(m for m in M if m[0] == name)
    s = SRC
    for old, new in reps:
        assert s.count(old) == 1, f"{name}: '{old[:50]}' xuat hien {s.count(old)} lan"
        s = s.replace(old, new)
    d = f"{WORK}/{name}"
    os.makedirs(d, exist_ok=True)
    p = f"{d}/cfg_reg_block.sv"
    open(p, "w").write(s)
    return p, note, equiv


def run(cmd, env=None, cwd=None, timeout=1200):
    e = dict(os.environ); e.update(env or {})
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, env=e, cwd=cwd, timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return 124, "TIMEOUT"


def cocotb(path, name, port_only):
    sb = f"{WORK}/{name}/sb_{'p' if port_only else 'f'}"
    shutil.rmtree(sb, ignore_errors=True)
    rc, out = run(f"COCOTB_RESULTS_FILE={sb}/res.xml FAST=1 make RTL={path} SIM_BUILD={sb} SEED=1 N_RAND={os.environ.get('NR', '3000')} PORT_ONLY={1 if port_only else 0} 2>&1", cwd=TB)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", out)
    if not m:
        return "COMPILE_ERR" if re.search(r"error|Unable", out) else "NO_RESULT", out[-300:]
    if int(m.group(3)):
        return "KILLED", ",".join(re.findall(r"cfg\w+|zz_\w+", " ".join(re.findall(r"(\w+)\s+FAIL", out)))[:3])
    soft = re.search(r"SOFT_WARNINGS=(\d+)", out)
    soft = int(soft.group(1)) if soft else 0
    return ("SOFT", f"{soft} canh bao mem") if soft else ("SURVIVED", "")


def sva(path, name):
    d = f"{WORK}/{name}/vl"
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    rc, out = run(f"verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_cfg -Mdir {d} -o tb "
                  f"{path} {ROOT}/sva/cfg_sva.sv {TB}/sv/tb_cfg.sv", timeout=1200)
    if rc != 0 or not os.path.exists(f"{d}/tb"):
        return "COMPILE_ERR", out[-300:]
    nc = os.environ.get("NC", "60000")
    soft = 0
    res = ("SURVIVED", "")
    for seed in (1, 2, 3):
        rc, o = run(f"{d}/tb +seed={seed} +ncyc={nc}")
        if "TB_DONE" not in o:
            first = [l for l in o.splitlines() if "Error" in l or "SVA" in l][:1]
            res = ("KILLED", (first[0][:90] if first else f"seed {seed} rc={rc}"))
            break
    shutil.rmtree(d, ignore_errors=True)
    if res[0] == "KILLED":
        return res
    return ("SOFT", f"{soft} vi pham mem") if soft else ("SURVIVED", "")


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    part = sys.argv[2] if len(sys.argv) > 2 else "all"
    names = NAMES if which == "all" else which.split(",")
    resf = os.environ.get("RESF", f"{WORK}/results.json")
    res = json.load(open(resf)) if os.path.exists(resf) else {}
    for n in names:
        p, note, equiv = make(n)
        r = res.get(n, {"note": note, "equiv": equiv})
        if part in ("all", "cocotb"):
            r["cocotb"] = cocotb(p, n, False)
            r["port"] = cocotb(p, n, True)
        if part in ("all", "sva"):
            r["sva"] = sva(p, n)
        res[n] = r
        print(f"{n:24s} cocotb={r.get('cocotb', ('-',))[0]:10s} port={r.get('port', ('-',))[0]:10s} sva={r.get('sva', ('-',))[0]:10s} "
              f"{'['+str(equiv)+'] ' if equiv else ''}| {note}", flush=True)
        json.dump(res, open(resf, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    os.makedirs(WORK, exist_ok=True)
    main()
