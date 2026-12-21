#!/usr/bin/env python3
"""Mutation testing viet tay cho line_buffer v4.0 (moi mutant sua DUNG 1 cho; old phai xuat hien dung 1 lan).
  python3 mutate_lbuf.py all|name1,name2 [cocotb|sva|all]     env: JOBS (mac dinh 4), RESF=<file ket qua>
He thong nen: control_fsm DA SUA OI-02 (rtl_fix/control_fsm_fixed.sv) + K1=1, vi RTL goc khong qua duoc bo test K = 1 (BUG-LBUF-01).
Phan loai cocotb: KILLED (cong), KILLED-internal (chi bi bat boi kiem tra bo nho trong REQ-LBUF-02), SURVIVED."""
import json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(f"{ROOT}/rtl/line_buffer.sv").read()
WORK = f"{ROOT}/build/mutL"
FSMFIX = f"{ROOT}/rtl_fix/control_fsm_fixed.sv"
TB = f"{ROOT}/tb/line_buffer"
M = []
def mut(name, old, new, note="", equiv=None):
    M.append((name, old, new, note, equiv))

# ---- chot cau hinh / frame_start
mut("cfg_h_w_swap", "in_height   <= cfg_in_height;", "in_height   <= cfg_in_width;", "chot nham chieu cao")
mut("cfg_w_h_swap", "in_width    <= cfg_in_width;", "in_width    <= cfg_in_height;", "chot nham chieu rong")
mut("cfg_stride_1", "stride      <= cfg_stride;", "stride      <= 2'd1;", "stride luon 1")
mut("cfg_pt_pl_swap", "pad_left    <= cfg_pad_left;", "pad_left    <= cfg_pad_top;", "pad_left lay pad_top")
mut("cfg_pt_zero", "pad_top     <= cfg_pad_top;", "pad_top     <= '0;", "pad_top luon 0")
mut("cfg_k_const3", "kernel_size <= cfg_kernel_size;", "kernel_size <= 3'd3;", "K luon 3")
mut("fs_wrow_zero", "written_row <= cfg_pad_top;", "written_row <= '0;", "written_row khong cong pad_top")
mut("fs_wrow_plus1", "written_row <= cfg_pad_top;", "written_row <= cfg_pad_top + 1;", "written_row lech +1")
mut("fs_wx_keep", "            wr_x        <= '0;\n            wr_y        <= '0;\n            written_row <= cfg_pad_top;", "            wr_y        <= '0;\n            written_row <= cfg_pad_top;", "frame_start khong xoa wr_x")
mut("fs_wy_keep", "            wr_x        <= '0;\n            wr_y        <= '0;\n            written_row <= cfg_pad_top;", "            wr_x        <= '0;\n            written_row <= cfg_pad_top;", "frame_start khong xoa wr_y")
# ---- duong ghi
mut("wr_no_ready", "end else if (valid_in && ready_in) begin", "end else if (valid_in) begin", "ghi ca khi khong ready")
mut("wr_needs_not_valid", "end else if (valid_in && ready_in) begin", "end else if (ready_in) begin", "ghi khong can valid")
mut("wx_le", "if (wr_x < in_width - 1) begin", "if (wr_x <= in_width - 1) begin", "hang dai them 1")
mut("wx_lt_m2", "if (wr_x < in_width - 1) begin", "if (wr_x < in_width - 2) begin", "hang ngan di 1")
mut("wy_wrap4", "if (wr_y < K_MAX - 1) begin", "if (wr_y < K_MAX - 2) begin", "chi dung 4 slot")
mut("wy_wrap6", "if (wr_y < K_MAX - 1) begin", "if (wr_y < K_MAX) begin", "6 slot (tran dia chi)")
mut("wy_nowrap", "                    wr_y <= 0;\n                end\n                written_row", "                    wr_y <= wr_y;\n                end\n                written_row", "wr_y khong quay ve 0")
mut("wrow_inc2", "written_row <= written_row + 1;", "written_row <= written_row + 2;", "written_row +2")
mut("wrow_noinc", "                written_row <= written_row + 1;\n", "", "written_row khong tang")
mut("wx_inc2", "wr_x <= wr_x + 1;", "wr_x <= wr_x + 2;", "wr_x +2")
mut("wdata_inv", "row_buf[row_addr(wr_y, wr_x)] <= data_in;", "row_buf[row_addr(wr_y, wr_x)] <= ~data_in;", "ghi dao bit")
mut("waddr_x1", "row_buf[row_addr(wr_y, wr_x)] <= data_in;", "row_buf[row_addr(wr_y, wr_x + 1)] <= data_in;", "dia chi ghi lech cot")
mut("waddr_y1", "row_buf[row_addr(wr_y, wr_x)] <= data_in;", "row_buf[row_addr(wr_y + 1, wr_x)] <= data_in;", "dia chi ghi lech slot")
mut("waddr_shift7", "row_addr = (ROW_ADDR_W'(r) << $clog2(MAX_DIM)) + ROW_ADDR_W'(c);", "row_addr = (ROW_ADDR_W'(r) << ($clog2(MAX_DIM) - 1)) + ROW_ADDR_W'(c);", "slot chong len nhau khi W > 128")
# ---- duong doc: toa do
mut("row_stride1", "row_idx  = $signed({1'b0, oy}) * stride + ky", "row_idx  = $signed({1'b0, oy}) * 1 + ky", "hang khong nhan stride")
mut("row_ky_kx", "* stride + ky - $signed({1'b0, pad_top});", "* stride + kx - $signed({1'b0, pad_top});", "hang dung kx")
mut("row_no_pad", "* stride + ky - $signed({1'b0, pad_top});", "* stride + ky;", "hang khong tru pad_top")
mut("row_pad_left", "* stride + ky - $signed({1'b0, pad_top});", "* stride + ky - $signed({1'b0, pad_left});", "hang tru pad_left")
mut("col_stride1", "col_idx  = $signed({1'b0, ox}) * stride + kx", "col_idx  = $signed({1'b0, ox}) * 1 + kx", "cot khong nhan stride")
mut("col_kx_ky", "* stride + kx - $signed({1'b0, pad_left});", "* stride + ky - $signed({1'b0, pad_left});", "cot dung ky")
mut("col_no_pad", "* stride + kx - $signed({1'b0, pad_left});", "* stride + kx;", "cot khong tru pad_left")
mut("col_pad_top", "* stride + kx - $signed({1'b0, pad_left});", "* stride + kx - $signed({1'b0, pad_top});", "cot tru pad_top")
mut("pad_no_top", "is_pad   = (row_idx < 0) || (row_idx >= in_height)", "is_pad   = (row_idx >= in_height)", "bo pad tren")
mut("pad_row_gt", "(row_idx >= in_height)", "(row_idx > in_height)", "pad duoi lech 1")
mut("pad_no_left", "|| (col_idx < 0) ||", "||", "bo pad trai")
mut("pad_col_gt", "(col_idx >= in_width);", "(col_idx > in_width);", "pad phai lech 1")
mut("pad_no_right", "|| (col_idx < 0) || (col_idx >= in_width);", "|| (col_idx < 0);", "bo pad phai")
mut("pad_no_bottom", "|| (row_idx >= in_height)", "", "bo pad duoi")
mut("phys_mod4", "phys_row = row_idx % K_MAX;", "phys_row = row_idx % 4;", "slot doc mod 4")
mut("phys_mod3", "phys_row = row_idx % K_MAX;", "phys_row = row_idx % 3;", "slot doc mod 3")
# ---- duong doc: du lieu
mut("lane_rev", "rd_data[i] <= cin_slice[i*ACT_WIDTH +: ACT_WIDTH];", "rd_data[i] <= cin_slice[(CIN_TILE-1-i)*ACT_WIDTH +: ACT_WIDTH];", "dao thu tu lane")
mut("tile_mul7", "[(cin_tile_cnt*CIN_TILE)*ACT_WIDTH +: CIN_TILE*ACT_WIDTH];", "[(cin_tile_cnt*(CIN_TILE-1))*ACT_WIDTH +: CIN_TILE*ACT_WIDTH];", "cin_tile chon sai")
mut("tile_always0", "[(cin_tile_cnt*CIN_TILE)*ACT_WIDTH +: CIN_TILE*ACT_WIDTH];", "[0 +: CIN_TILE*ACT_WIDTH];", "luon tile 0")
mut("pad_nonzero", "                    rd_data[i] <= '0;", "                    rd_data[i] <= '1;", "pad tra ve -1")
mut("pad_half", "                for (int i = 0; i < CIN_TILE; i++) begin\n                    rd_data[i] <= '0;", "                for (int i = 0; i < CIN_TILE/2; i++) begin\n                    rd_data[i] <= '0;", "pad chi xoa 4 lane (lane cao giu cu)")
mut("rd_always", "        if (rd_en) begin\n            if (is_pad)", "        if (1'b1) begin\n            if (is_pad)", "rd_data doi ca khi rd_en = 0")
mut("bv_const1", "buf_rd_valid <= rd_en;", "buf_rd_valid <= 1'b1;", "buf_rd_valid luon 1")
mut("bv_not_pad", "buf_rd_valid <= rd_en;", "buf_rd_valid <= rd_en && !is_pad;", "valid mat o tap pad")
mut("bv_rst1", "        buf_rd_valid <= '0;\n", "        buf_rd_valid <= '1;\n", "buf_rd_valid reset = 1")
# ---- max_row_needed / window_ready
mut("mrn_k_m1", "max_row_needed <= $signed({1'b0, oy_scaled}) + kernel_size;", "max_row_needed <= $signed({1'b0, oy_scaled}) + kernel_size - 1;", "can it hang hon 1")
mut("mrn_k_p1", "max_row_needed <= $signed({1'b0, oy_scaled}) + kernel_size;", "max_row_needed <= $signed({1'b0, oy_scaled}) + kernel_size + 1;", "can nhieu hang hon 1 (co the treo)")
mut("mrn_clamp_nopad", "max_row_needed <= $signed({1'b0, in_height}) + $signed({1'b0, pad_top});", "max_row_needed <= $signed({1'b0, in_height});", "clamp thieu pad_top")
mut("mrn_clamp_p1", "max_row_needed <= $signed({1'b0, in_height}) + $signed({1'b0, pad_top});", "max_row_needed <= $signed({1'b0, in_height}) + $signed({1'b0, pad_top}) + 1;", "clamp +1 (treo cuoi anh)")
mut("mrn_cond_ge", "> $signed({1'b0, in_height}) - 1)", ">= $signed({1'b0, in_height}) - 1)", "dieu kien clamp >=")
mut("mrn_cond_k", "+ (kernel_size - 1) - $signed", "+ (kernel_size) - $signed", "dieu kien clamp thieu 1")
mut("mrn_cond_nopad", "+ (kernel_size - 1) - $signed({1'b0, pad_top})", "+ (kernel_size - 1)", "dieu kien clamp bo pad_top")
mut("oys_noshift", "{oy[DIM_W-2:0], 1'b0}", "oy", "oy_scaled khong nhan 2")
mut("oys_ne1", "(stride == 2'd2) ? {oy[DIM_W-2:0], 1'b0} : oy;", "(stride != 2'd1) ? {oy[DIM_W-2:0], 1'b0} : oy;", "stride != 1 thay == 2 (tuong duong voi stride hop le)", equiv="stride chi nhan 1 hoac 2 (cfg_error); 0 va 3 khong hop le")
mut("wr_gt", "assign window_ready = (written_row >= max_row_needed);", "assign window_ready = (written_row > max_row_needed);", "window_ready doi hoi them 1 hang")
mut("wr_lt_bad", "assign window_ready = (written_row >= max_row_needed);", "assign window_ready = (written_row >= max_row_needed - 1);", "window_ready som 1 hang")
mut("ri_const1", "assign ready_in     = !window_ready;", "assign ready_in     = 1'b1;", "luon nhan pixel (ghi de hang con can)")
mut("ri_ne", "assign ready_in     = !window_ready;", "assign ready_in     = window_ready;", "ready_in dao cuc")
mut("rst_wrow", "        written_row  <= '0;\n        buf_rd_valid", "        written_row  <= 10'd5;\n        buf_rd_valid", "written_row reset khac 0")
mut("rst_mrn", "        max_row_needed <= '0;", "        max_row_needed <= 11'd9;", "max_row_needed reset khac 0")

def make(name):
    n, old, new = next((m[0], m[1], m[2]) for m in M if m[0] == name)
    assert SRC.count(old) == 1, f"{name}: old xuat hien {SRC.count(old)} lan"
    os.makedirs(WORK, exist_ok=True)
    path = f"{WORK}/{name}.sv"
    open(path, "w").write(SRC.replace(old, new))
    return path

def run(cmd, env=None, cwd=None, timeout=1500):
    e = dict(os.environ); e.update(env or {})
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, env=e, cwd=cwd, timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return 124, "TIMEOUT"

def cocotb(path, name):
    sb = f"sim_build_m_{name}"
    run(f"rm -rf {sb} results.xml", cwd=TB)
    rc, out = run("make", dict(RTL=path, SIM_BUILD=sb, FSMRTL=FSMFIX, FIX="1", K1="1", SEED="1", N_RAND="10", FAST="1"), TB)
    run(f"rm -rf {sb}", cwd=TB)
    if "TESTS=" not in out:
        return "KILLED", "compile/elab fail"
    m = re.search(r"FAIL=(\d+)", out)
    if m and int(m.group(1)) > 0:
        errs = [l for l in out.splitlines() if " ERROR " in l and ("lbuf" in l or "co" in l)]
        errl = [l for l in errs if "REQ-LBUF-02" not in l and "het gioi han" not in l]
        tag = "KILLED" if (errl or any("het gioi han" in l for l in errs)) else "KILLED-internal"
        return tag, (errs[0].split("test ")[-1][:90] if errs else "FAIL")
    return "SURVIVED", ""

def sva(path, name):
    d = f"{WORK}/vl_{name}"
    rc, out = run(f"verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_lbuf -Mdir {d} -o tb {FSMFIX} {path} {TB}/sv/tb_lbuf.sv")
    if rc != 0:
        return "KILLED", "verilator build fail"
    for seed in (1, 2):
        rc, out = run(f"timeout 300 {d}/tb +seed={seed} +nframes=120 +k1=1")
        if "TB_DONE" not in out:
            first = [l for l in out.splitlines() if "Error" in l or "TB_FAIL" in l]
            run(f"rm -rf {d}")
            return "KILLED", (first[0][:90] if first else f"seed {seed} rc={rc}")
    run(f"rm -rf {d}")
    return "SURVIVED", ""

def one(args):
    name, modes = args
    path = make(name)
    res = {}
    if modes in ("cocotb", "all"): res["cocotb"] = cocotb(path, name)
    if modes in ("sva", "all"): res["sva"] = sva(path, name)
    return name, res

def main():
    names = [m[0] for m in M] if sys.argv[1] == "all" else sys.argv[1].split(",")
    modes = sys.argv[2] if len(sys.argv) > 2 else "all"
    resf = os.environ.get("RESF", f"{ROOT}/build/mutL_res.json")
    out = json.load(open(resf)) if os.path.exists(resf) else {}
    with ThreadPoolExecutor(int(os.environ.get("JOBS", "4"))) as ex:
        for name, res in ex.map(one, [(n, modes) for n in names]):
            out.setdefault(name, {}).update(res)
            print(name, res, flush=True)
            json.dump(out, open(resf, "w"), indent=1)
    notes = {m[0]: (m[3], m[4]) for m in M}
    surv = [n for n in names if any(v[0] == "SURVIVED" for v in out[n].values())]
    print("so mutant:", len(names), " SURVIVED (it nhat 1 che do):", surv)

if __name__ == "__main__":
    main()
