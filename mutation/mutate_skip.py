#!/usr/bin/env python3
"""Mutation testing viet tay cho skip_mem v4.0 (moi mutant sua DUNG 1 cho; old phai xuat hien dung 1 lan).
  python3 mutate_skip.py all|name1,name2 [cocotb|sva|all]      ho tro RESF=<file ket qua>, NR=<N_RAND>, NC=<so cycle SV>
Ket qua moi mutant: KILLED | SOFT (chi kiem mem) | SURVIVED | COMPILE_ERR.
Cot: cocotb (day du), port (cocotb chi nhin cong), sva (Verilator)."""
import json, os, re, subprocess, sys, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RTL = f"{ROOT}/rtl/skip_mem.sv"
WORK = f"{ROOT}/build/muts"
TB = f"{ROOT}/tb/skip_mem"
SRC = open(RTL).read()

M = []
def mut(name, reps, note="", equiv=None):
    M.append((name, reps, note, equiv))

W_IF = "if (valid_in && ready_in)\n            mem[wr_ptr] <= data_in;"
PTR_BLOCK = ("        else if (frame_start)\n            wr_ptr <= '0;\n"
             "        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);")
RD_FS = "            if (frame_start)\n                rd_ptr <= '0;\n            else if (rd_en)\n                rd_ptr <= rd_ptr + 1'b1;"
UNP = "rd_data_q[gj*ACT_WIDTH +: ACT_WIDTH]"
RSTB = "            rd_valid_q <= 1'b0;\n            rd_data_q  <= '0;\n            rd_ptr     <= '0;"

mut("ready_zero", [("assign ready_in = 1'b1;", "assign ready_in = 1'b0;")], "ready_in = 0")
mut("ready_not_last", [("assign ready_in = 1'b1;", "assign ready_in = !last_in;")], "ready_in phu thuoc last_in")
mut("load_done_no_last", [("assign load_done = valid_in && ready_in && last_in;", "assign load_done = valid_in && ready_in;")], "load_done thieu last_in")
mut("load_done_no_valid", [("assign load_done = valid_in && ready_in && last_in;", "assign load_done = last_in;")], "load_done thieu valid_in")
mut("write_ignores_valid", [(W_IF, "if (ready_in)\n            mem[wr_ptr] <= data_in;")], "ghi khong can valid_in")
mut("write_addr_plus1", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr + 1'b1] <= data_in;")], "ghi lech dia chi +1")
mut("write_lsb_lost", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr] <= {data_in[WORD_W-1:1], 1'b0};")], "mat bit 0")
mut("write_msb_lost", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr] <= {1'b0, data_in[WORD_W-2:0]};")], "mat bit 63")
mut("write_hi_half_lost", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr] <= {32'b0, data_in[31:0]};")], "mat nua tren word")
mut("write_byte_swap", [("mem[wr_ptr] <= data_in;", "mem[wr_ptr] <= {data_in[WORD_W-1:16], data_in[7:0], data_in[15:8]};")], "doi cho 2 byte thap")
mut("ptr_no_wrap_on_last", [("wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);", "wr_ptr <= wr_ptr + 1'b1;")], "last_in khong dua wr_ptr ve 0")
mut("ptr_inc_without_valid", [("else if (valid_in && ready_in)\n            wr_ptr", "else if (ready_in)\n            wr_ptr")], "wr_ptr tang khi khong valid")
mut("ptr_last_without_valid", [("        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);",
                                "        else if (last_in)\n            wr_ptr <= '0;\n        else if (valid_in && ready_in)\n            wr_ptr <= wr_ptr + 1'b1;")], "last_in khi valid=0 cung xoa wr_ptr")
mut("ptr_fs_ignored", [("else if (frame_start)\n            wr_ptr <= '0;", "else if (1'b0)\n            wr_ptr <= '0;")], "frame_start khong xoa wr_ptr")
mut("ptr_fs_sets_1", [("else if (frame_start)\n            wr_ptr <= '0;", "else if (frame_start)\n            wr_ptr <= 1;")], "frame_start dua wr_ptr ve 1")
mut("ptr_wrap1024", [("(wr_ptr + 1'b1)", "((wr_ptr + 1'b1) & 11'd1023)")], "wr_ptr quay vong o 1024")
mut("ptr_prio_swap", [(PTR_BLOCK, "        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);\n        else if (frame_start)\n            wr_ptr <= '0;")],
    "doi uu tien valid_in / frame_start (wr_ptr)", equiv="contract")
mut("rptr_fs_ignored", [(RD_FS, "            if (1'b0)\n                rd_ptr <= '0;\n            else if (rd_en)\n                rd_ptr <= rd_ptr + 1'b1;")], "frame_start khong xoa rd_ptr")
mut("rptr_fs_sets_1", [(RD_FS, "            if (frame_start)\n                rd_ptr <= 1;\n            else if (rd_en)\n                rd_ptr <= rd_ptr + 1'b1;")], "frame_start dua rd_ptr ve 1")
mut("rptr_no_inc", [(RD_FS, "            if (frame_start)\n                rd_ptr <= '0;")], "rd_ptr khong tang")
mut("rptr_inc_always", [(RD_FS, "            if (frame_start)\n                rd_ptr <= '0;\n            else\n                rd_ptr <= rd_ptr + 1'b1;")], "rd_ptr tang moi cycle (khong can rd_en)")
mut("rptr_inc_by_valid", [(RD_FS, "            if (frame_start)\n                rd_ptr <= '0;\n            else if (rd_en || valid_in)\n                rd_ptr <= rd_ptr + 1'b1;")], "rd_ptr tang ca khi ghi")
mut("rptr_inc2", [(RD_FS, "            if (frame_start)\n                rd_ptr <= '0;\n            else if (rd_en)\n                rd_ptr <= rd_ptr + 2'd2;")], "rd_ptr tang 2")
mut("rptr_wrap1024", [(RD_FS, "            if (frame_start)\n                rd_ptr <= '0;\n            else if (rd_en)\n                rd_ptr <= (rd_ptr + 1'b1) & 11'd1023;")], "rd_ptr quay vong o 1024")
mut("rptr_wrap_last", [(RD_FS, "            if (frame_start)\n                rd_ptr <= '0;\n            else if (rd_en)\n                rd_ptr <= last_in ? '0 : rd_ptr + 1'b1;")], "last_in cung xoa rd_ptr")
mut("rptr_prio_swap", [(RD_FS, "            if (rd_en)\n                rd_ptr <= rd_ptr + 1'b1;\n            else if (frame_start)\n                rd_ptr <= '0;")],
    "doi uu tien rd_en / frame_start (rd_ptr)", equiv="contract")
mut("rd_uses_wrptr", [("rd_data_q <= mem[rd_ptr];", "rd_data_q <= mem[wr_ptr];")], "doc theo wr_ptr")
mut("rd_addr_plus1", [("rd_data_q <= mem[rd_ptr];", "rd_data_q <= mem[rd_ptr + 1'b1];")], "doc lech +1")
mut("rd_addr_post_inc", [("rd_data_q <= mem[rd_ptr];", "rd_data_q <= mem[rd_ptr - 1'b1];")], "doc o rd_ptr-1")
mut("rd_no_hold", [("if (rd_en)\n                rd_data_q <= mem[rd_ptr];", "rd_data_q <= mem[rd_ptr];")], "rd_skip khong giu khi rd_en=0 (soft)")
mut("rd_valid_const1", [("rd_valid_q <= rd_en;", "rd_valid_q <= 1'b1;")], "rd_valid luon 1")
mut("rd_valid_comb", [("assign rd_valid  = rd_valid_q;", "assign rd_valid  = rd_en;")], "rd_valid to hop")
mut("rd_valid_lat2", [("    logic              rd_valid_q;", "    logic rd_valid_q;\n    logic rd_en_d;\n    always_ff @(posedge clk) rd_en_d <= rd_en;"),
                      ("rd_valid_q <= rd_en;", "rd_valid_q <= rd_en_d;")], "rd_valid tre 2 cycle")
mut("rd_valid_sticky", [("rd_valid_q <= rd_en;", "rd_valid_q <= rd_en | rd_valid_q;")], "rd_valid khong ha xuong")
mut("rd_bypass_write", [("rd_data_q <= mem[rd_ptr];", "rd_data_q <= (valid_in && (wr_ptr == rd_ptr)) ? data_in : mem[rd_ptr];")],
    "doc thay du lieu dang ghi cung cycle", equiv="contract")
mut("unpack_lane_reverse", [(UNP, "rd_data_q[(COUT_TILE-1-gj)*ACT_WIDTH +: ACT_WIDTH]")], "dao thu tu lane")
mut("unpack_lane_swap01", [(UNP, "rd_data_q[((gj < 2 ? 1 - gj : gj))*ACT_WIDTH +: ACT_WIDTH]")], "doi cho lane 0 va 1")
mut("depth_2047", [("parameter int SKIP_DEPTH = 2048,", "parameter int SKIP_DEPTH = 2047,")], "DEPTH = 2047")
mut("rst_wrptr_none", [("if (!rst_n)\n            wr_ptr <= '0;", "if (1'b0)\n            wr_ptr <= '0;")], "reset khong xoa wr_ptr")
mut("rst_rdvalid_none", [("            rd_valid_q <= 1'b0;\n            rd_data_q  <= '0;\n            rd_ptr", "            rd_data_q  <= '0;\n            rd_ptr")], "reset khong xoa rd_valid")
mut("rst_rddata_none", [("            rd_data_q  <= '0;\n            rd_ptr", "            rd_ptr")], "reset khong xoa rd_data (soft)")
mut("rst_rdptr_none", [("            rd_data_q  <= '0;\n            rd_ptr     <= '0;", "            rd_data_q  <= '0;")], "reset khong xoa rd_ptr")
mut("rst_sync_wrptr", [("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n)\n            wr_ptr", "always_ff @(posedge clk) begin\n        if (!rst_n)\n            wr_ptr")], "reset dong bo cho wr_ptr")
mut("rst_sync_read", [("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n) begin\n            rd_valid_q", "always_ff @(posedge clk) begin\n        if (!rst_n) begin\n            rd_valid_q")], "reset dong bo cho phia doc")
mut("rst_wrptr_active_high", [("if (!rst_n)\n            wr_ptr <= '0;", "if (rst_n)\n            wr_ptr <= '0;")], "reset sai cuc")
mut("write_blocked_in_reset", [(W_IF, "if (rst_n && valid_in && ready_in)\n            mem[wr_ptr] <= data_in;")], "chan ghi trong luc reset", equiv="contract")

NAMES = [m[0] for m in M]


def make(name):
    _, reps, note, equiv = next(m for m in M if m[0] == name)
    s = SRC
    for old, new in reps:
        assert s.count(old) == 1, f"{name}: '{old[:50]}' xuat hien {s.count(old)} lan"
        s = s.replace(old, new)
    d = f"{WORK}/{name}"
    os.makedirs(d, exist_ok=True)
    p = f"{d}/skip_mem.sv"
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
        return "KILLED", ",".join(re.findall(r"skip\w+|zz_\w+", " ".join(re.findall(r"(\w+)\s+FAIL", out)))[:3])
    soft = re.search(r"SOFT_WARNINGS=(\d+)", out)
    soft = int(soft.group(1)) if soft else 0
    return ("SOFT", f"{soft} canh bao mem") if soft else ("SURVIVED", "")


def sva(path, name):
    d = f"{WORK}/{name}/vl"
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    rc, out = run(f"verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_skip -Mdir {d} -o tb "
                  f"{path} {ROOT}/sva/skip_sva.sv {TB}/sv/tb_skip.sv", timeout=1200)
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
