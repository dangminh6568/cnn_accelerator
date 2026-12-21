#!/usr/bin/env python3
"""Mutation testing viet tay cho weight_mem v4.0 (moi mutant sua DUNG 1 cho; old phai xuat hien dung 1 lan).
  python3 mutate_weight.py all|name1,name2 [cocotb|sva|all]      ho tro RESF=<file ket qua>, NR=<N_RAND>, NC=<so cycle SV>
Ket qua moi mutant: KILLED | SOFT (chi kiem mem) | SURVIVED | COMPILE_ERR.
Cot: cocotb (day du), port (cocotb chi nhin cong), sva (Verilator)."""
import json, os, re, subprocess, sys, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RTL = f"{ROOT}/rtl/weight_mem.sv"
WORK = f"{ROOT}/build/mutw"
TB = f"{ROOT}/tb/weight_mem"
SRC = open(RTL).read()

M = []
def mut(name, reps, note="", equiv=None):
    """equiv: None = ky vong bi bat; 'contract' = tuong duong trong hop dong (chi khac ngoai hop dong)."""
    M.append((name, reps, note, equiv))

W_IF = "if (valid_in && ready_in)\n            mem[wr_ptr] <= data_in;"
PTR_BLOCK = ("        else if (frame_start)\n            wr_ptr <= '0;\n"
             "        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);")
ADDR = ("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))\n"
        "              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)")
UNP = "rd_data_q[(gi*COUT_TILE + gj)*ACT_WIDTH +: ACT_WIDTH]"
LATCH_OLD = "        end else if (frame_start) begin\n            kernel_size   <= cfg_kernel_size;"

def addr(new):
    return [(ADDR, new)]

# --- ready / load_done
mut("ready_zero", [("assign ready_in = 1'b1;", "assign ready_in = 1'b0;")], "ready_in = 0")
mut("ready_not_last", [("assign ready_in = 1'b1;", "assign ready_in = !last_in;")], "ready_in phu thuoc last_in")
mut("load_done_no_last", [("assign load_done = valid_in && ready_in && last_in;", "assign load_done = valid_in && ready_in;")], "load_done thieu last_in")
mut("load_done_no_valid", [("assign load_done = valid_in && ready_in && last_in;", "assign load_done = last_in;")], "load_done thieu valid_in")
# --- ghi
mut("write_ignores_valid", [(W_IF, "if (ready_in)\n            mem[wr_ptr] <= data_in;")], "ghi khong can valid_in")
mut("write_addr_plus1", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr + 1'b1] <= data_in;")], "ghi lech dia chi +1")
mut("write_lsb_lost", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr] <= {data_in[WORD_W-1:1], 1'b0};")], "mat bit 0 cua du lieu")
mut("write_msb_lost", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr] <= {1'b0, data_in[WORD_W-2:0]};")], "mat bit 511")
mut("write_hi_half_lost", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr] <= {256'b0, data_in[255:0]};")], "mat nua tren cua word")
mut("write_byte_swap", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr] <= {data_in[WORD_W-1:16], data_in[7:0], data_in[15:8]};")], "doi cho 2 byte thap")
# --- con tro
mut("ptr_no_wrap_on_last", [("wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);", "wr_ptr <= wr_ptr + 1'b1;")], "last_in khong dua con tro ve 0")
mut("ptr_inc_without_valid", [("else if (valid_in && ready_in)\n            wr_ptr", "else if (ready_in)\n            wr_ptr")], "con tro tang khi khong co valid")
mut("ptr_last_without_valid", [("        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);",
                                "        else if (last_in)\n            wr_ptr <= '0;\n        else if (valid_in && ready_in)\n            wr_ptr <= wr_ptr + 1'b1;")],
    "last_in khi valid=0 cung dua con tro ve 0")
mut("ptr_fs_ignored", [("else if (frame_start)\n            wr_ptr <= '0;", "else if (1'b0)\n            wr_ptr <= '0;")], "frame_start khong dua con tro ve 0")
mut("ptr_fs_sets_1", [("else if (frame_start)\n            wr_ptr <= '0;", "else if (frame_start)\n            wr_ptr <= 1;")], "frame_start dua con tro ve 1")
mut("ptr_wrap1024", [("(wr_ptr + 1'b1)", "((wr_ptr + 1'b1) & 11'd1023)")], "con tro quay vong o 1024")
mut("ptr_prio_swap", [(PTR_BLOCK, "        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);\n"
                       "        else if (frame_start)\n            wr_ptr <= '0;")], "doi uu tien valid_in / frame_start", equiv="contract")
# --- chot cau hinh
mut("latch_every_cycle", [(LATCH_OLD, "        end else if (1'b1) begin\n            kernel_size   <= cfg_kernel_size;")], "chot cau hinh o MOI cycle (khong can frame_start)")
mut("latch_ncin_none", [("num_cin_tiles <= cfg_num_cin_tiles;", "num_cin_tiles <= num_cin_tiles;")], "khong chot num_cin_tiles")
mut("latch_kernel_none", [("kernel_size   <= cfg_kernel_size;", "kernel_size   <= kernel_size;")], "khong chot kernel_size")
mut("latch_ncin_3bit", [("num_cin_tiles <= cfg_num_cin_tiles;", "num_cin_tiles <= {1'b0, cfg_num_cin_tiles[2:0]};")], "num_cin_tiles chi 3 bit (ncin = 8 -> 0)")
mut("latch_kernel_2bit", [("kernel_size   <= cfg_kernel_size;", "kernel_size   <= {1'b0, cfg_kernel_size[1:0]};")], "kernel_size chi 2 bit (K = 5 -> 1)")
mut("latch_swap_fields", [("kernel_size   <= cfg_kernel_size;", "kernel_size   <= cfg_num_cin_tiles[2:0];"),
                          ("num_cin_tiles <= cfg_num_cin_tiles;", "num_cin_tiles <= {1'b0, cfg_kernel_size};")], "doi cho hai truong cau hinh")
mut("latch_with_valid_gate", [(LATCH_OLD, "        end else if (frame_start && !valid_in) begin\n            kernel_size   <= cfg_kernel_size;")],
    "frame_start bi chan khi valid_in (khong chot cfg)", equiv="contract")
# --- dia chi doc
mut("addr_swap_kyx", addr("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(kx)) * 32'(kernel_size) + 32'(ky))\n              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)"), "doi ky <-> kx")
mut("addr_no_kx", addr("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size))\n              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)"), "thieu kx")
mut("addr_no_ky", addr("((32'(cout_tile_cnt) * 32'(kernel_size)) * 32'(kernel_size) + 32'(kx))\n              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)"), "thieu ky")
mut("addr_no_cit", addr("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))\n              * 32'(num_cin_tiles)"), "thieu cin_tile")
mut("addr_no_ncin_mult", addr("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))\n              + 32'(cin_tile_cnt)"), "khong nhan num_cin_tiles")
mut("addr_ct_x_kk", addr("((32'(cout_tile_cnt) * 32'(kernel_size) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))\n              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)"), "ct nhan K*K trong ngoac (sai he so)")
mut("addr_cfg_k_direct", addr("((32'(cout_tile_cnt) * 32'(cfg_kernel_size) + 32'(ky)) * 32'(cfg_kernel_size) + 32'(kx))\n              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)"), "dung cfg_kernel_size (chua chot) thay vi gia tri da chot")
mut("addr_cfg_ncin_direct", addr("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))\n              * 32'(cfg_num_cin_tiles) + 32'(cin_tile_cnt)"), "dung cfg_num_cin_tiles (chua chot)")
mut("addr_width10", [("rd_addr = ADDR_W'(", "rd_addr = 10'(")], "dia chi doc chi 10 bit")
mut("addr_ncin_3bit", addr("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))\n              * 32'(num_cin_tiles[2:0]) + 32'(cin_tile_cnt)"), "num_cin_tiles cat 3 bit trong dia chi")
mut("addr_ct_2bit", addr("((32'(cout_tile_cnt[1:0]) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))\n              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)"), "cout_tile_cnt chi 2 bit")
mut("addr_cit_2bit", addr("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky)) * 32'(kernel_size) + 32'(kx))\n              * 32'(num_cin_tiles) + 32'(cin_tile_cnt[1:0])"), "cin_tile_cnt chi 2 bit")
mut("addr_ky_2bit", addr("((32'(cout_tile_cnt) * 32'(kernel_size) + 32'(ky[1:0])) * 32'(kernel_size) + 32'(kx))\n              * 32'(num_cin_tiles) + 32'(cin_tile_cnt)"), "ky chi 2 bit")
mut("depth_1599", [("* (MAX_CIN/CIN_TILE), // 1600", "* (MAX_CIN/CIN_TILE) - 1, // 1599")], "DEPTH = 1599 (thieu dia chi 1599)")
mut("addrw_10", [("localparam int ADDR_W = $clog2(DEPTH)", "localparam int ADDR_W = $clog2(DEPTH) - 1")], "ADDR_W = 10")
# --- doc
RD_OLD = "if (rd_en)\n                rd_data_q <= mem[rd_addr];"
mut("rd_no_hold", [(RD_OLD, "rd_data_q <= mem[rd_addr];")], "rd_weight khong giu khi rd_en=0 (soft)")
mut("rd_valid_const1", [("rd_valid_q <= rd_en;", "rd_valid_q <= 1'b1;")], "rd_valid luon 1")
mut("rd_valid_comb", [("assign rd_valid  = rd_valid_q;", "assign rd_valid  = rd_en;")], "rd_valid to hop (khong tre)")
mut("rd_valid_lat2", [("    logic              rd_valid_q;", "    logic rd_valid_q;\n    logic rd_en_d;\n    always_ff @(posedge clk) rd_en_d <= rd_en;"),
                      ("rd_valid_q <= rd_en;", "rd_valid_q <= rd_en_d;")], "rd_valid tre 2 cycle")
mut("rd_valid_sticky", [("rd_valid_q <= rd_en;", "rd_valid_q <= rd_en | rd_valid_q;")], "rd_valid khong ha xuong")
mut("rd_bypass_write", [("rd_data_q <= mem[rd_addr];", "rd_data_q <= (valid_in && (wr_ptr == rd_addr)) ? data_in : mem[rd_addr];")],
    "doc thay du lieu dang ghi cung cycle", equiv="contract")
# --- unpack
mut("unpack_swap_ij", [(UNP, "rd_data_q[(gj*CIN_TILE + gi)*ACT_WIDTH +: ACT_WIDTH]")], "doi chi so hang/cot khi unpack")
mut("unpack_col_reverse", [(UNP, "rd_data_q[(gi*COUT_TILE + (COUT_TILE-1-gj))*ACT_WIDTH +: ACT_WIDTH]")], "dao thu tu cot")
mut("unpack_row_reverse", [(UNP, "rd_data_q[((CIN_TILE-1-gi)*COUT_TILE + gj)*ACT_WIDTH +: ACT_WIDTH]")], "dao thu tu hang")
# --- reset
mut("rst_wrptr_none", [("if (!rst_n)\n            wr_ptr <= '0;", "if (1'b0)\n            wr_ptr <= '0;")], "reset khong xoa wr_ptr")
mut("rst_rdvalid_none", [("            rd_valid_q <= 1'b0;\n            rd_data_q  <= '0;", "            rd_data_q  <= '0;")], "reset khong xoa rd_valid")
mut("rst_rddata_none", [("            rd_valid_q <= 1'b0;\n            rd_data_q  <= '0;", "            rd_valid_q <= 1'b0;")], "reset khong xoa rd_data (soft)")
mut("rst_kernel_none", [("            kernel_size   <= '0;\n            num_cin_tiles <= '0;\n        end else if", "            num_cin_tiles <= '0;\n        end else if")], "reset khong xoa kernel_size")
mut("rst_ncin_none", [("            kernel_size   <= '0;\n            num_cin_tiles <= '0;\n        end else if", "            kernel_size   <= '0;\n        end else if")], "reset khong xoa num_cin_tiles")
mut("rst_sync_wrptr", [("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n)\n            wr_ptr", "always_ff @(posedge clk) begin\n        if (!rst_n)\n            wr_ptr")],
    "reset dong bo cho wr_ptr")
mut("rst_sync_latch", [("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n) begin\n            kernel_size", "always_ff @(posedge clk) begin\n        if (!rst_n) begin\n            kernel_size")],
    "reset dong bo cho cau hinh da chot")
mut("rst_sync_read", [("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n) begin\n            rd_valid_q", "always_ff @(posedge clk) begin\n        if (!rst_n) begin\n            rd_valid_q")],
    "reset dong bo cho phia doc")
mut("rst_wrptr_active_high", [("if (!rst_n)\n            wr_ptr <= '0;", "if (rst_n)\n            wr_ptr <= '0;")], "reset sai cuc")
mut("write_blocked_in_reset", [(W_IF, "if (rst_n && valid_in && ready_in)\n            mem[wr_ptr] <= data_in;")],
    "chan ghi trong luc reset", equiv="contract")

NAMES = [m[0] for m in M]


def make(name):
    _, reps, note, equiv = next(m for m in M if m[0] == name)
    s = SRC
    for old, new in reps:
        assert s.count(old) == 1, f"{name}: '{old[:50]}' xuat hien {s.count(old)} lan"
        s = s.replace(old, new)
    d = f"{WORK}/{name}"
    os.makedirs(d, exist_ok=True)
    p = f"{d}/weight_mem.sv"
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
    rc, out = run(f"make RTL={path} SIM_BUILD={sb} SEED=1 N_RAND={os.environ.get('NR', '4000')} PORT_ONLY={1 if port_only else 0} 2>&1", cwd=TB)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", out)
    if not m:
        return "COMPILE_ERR" if re.search(r"error|Unable", out) else "NO_RESULT", out[-300:]
    if int(m.group(3)):
        return "KILLED", ",".join(re.findall(r"wmem\w+|zz_\w+", " ".join(re.findall(r"(\w+)\s+FAIL", out)))[:3])
    soft = re.search(r"SOFT_WARNINGS=(\d+)", out)
    soft = int(soft.group(1)) if soft else 0
    return ("SOFT", f"{soft} canh bao mem") if soft else ("SURVIVED", "")


def sva(path, name):
    d = f"{WORK}/{name}/vl"
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    rc, out = run(f"verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_weight -Mdir {d} -o tb "
                  f"{path} {ROOT}/sva/weight_sva.sv {TB}/sv/tb_weight.sv", timeout=1200)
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
        m = re.search(r"soft_hold_viol=(\d+) soft_rst0_viol=(\d+)", o)
        if m and (int(m.group(1)) or int(m.group(2))):
            soft += int(m.group(1)) + int(m.group(2))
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
