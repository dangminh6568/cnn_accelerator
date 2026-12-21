#!/usr/bin/env python3
"""Mutation testing viet tay cho bias_mem v4.0 (moi mutant sua DUNG 1 cho; old phai xuat hien dung 1 lan).
  python3 mutate_bias.py all [cocotb|sva|all]      ho tro RESF=<file ket qua>, NR=<N_RAND>, NC=<so cycle SV>
Ket qua moi mutant: KILLED | SOFT (chi kiem mem) | SURVIVED | COMPILE_ERR.
Cot: cocotb (day du), port (cocotb chi nhin cong), sva (Verilator)."""
import json, os, re, subprocess, sys, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RTL = f"{ROOT}/rtl/bias_mem.sv"
WORK = f"{ROOT}/build/mutb"
TB = f"{ROOT}/tb/bias_mem"
SRC = open(RTL).read()

M = []
def mut(name, reps, note="", equiv=None):
    """equiv: None = ky vong bi bat; 'contract' = tuong duong trong hop dong (chi khac ngoai hop dong);
    'formula' = tuong duong khi rd_base can theo 8 nhung khac cong thuc cua spec."""
    M.append((name, reps, note, equiv))

W_IF = "if (valid_in && ready_in)\n            bias_reg[wr_ptr] <= data_in;"
PTR_BLOCK = ("        else if (frame_start)\n            wr_ptr <= '0;\n"
             "        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);")

# --- ready / load_done
mut("ready_zero", [("assign ready_in = 1'b1;", "assign ready_in = 1'b0;")], "ready_in = 0")
mut("ready_not_last", [("assign ready_in = 1'b1;", "assign ready_in = !last_in;")], "ready_in phu thuoc last_in")
mut("load_done_no_last", [("assign load_done = valid_in && ready_in && last_in;", "assign load_done = valid_in && ready_in;")], "load_done thieu last_in")
mut("load_done_no_valid", [("assign load_done = valid_in && ready_in && last_in;", "assign load_done = last_in;")], "load_done thieu valid_in")
# --- ghi
mut("write_ignores_valid", [(W_IF, "if (ready_in)\n            bias_reg[wr_ptr] <= data_in;")], "ghi khong can valid_in")
mut("write_addr_plus1", [("bias_reg[wr_ptr] <= data_in;", "bias_reg[wr_ptr + 1'b1] <= data_in;")], "ghi lech dia chi +1")
mut("write_lsb_lost", [("bias_reg[wr_ptr] <= data_in;", "bias_reg[wr_ptr] <= {data_in[31:1], 1'b0};")], "mat bit 0 cua du lieu")
mut("write_trunc16", [("bias_reg[wr_ptr] <= data_in;", "bias_reg[wr_ptr] <= {{16{data_in[15]}}, data_in[15:0]};")], "cat du lieu con 16 bit")
mut("write_sign_msb_clear", [("bias_reg[wr_ptr] <= data_in;", "bias_reg[wr_ptr] <= {1'b0, data_in[30:0]};")], "xoa bit dau")
# --- con tro
mut("ptr_no_wrap_on_last", [("wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);", "wr_ptr <= wr_ptr + 1'b1;")], "last_in khong dua con tro ve 0")
mut("ptr_inc_without_valid", [("else if (valid_in && ready_in)\n            wr_ptr", "else if (ready_in)\n            wr_ptr")], "con tro tang khi khong co valid")
mut("ptr_last_without_valid", [("        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);",
                                "        else if (last_in)\n            wr_ptr <= '0;\n        else if (valid_in && ready_in)\n            wr_ptr <= wr_ptr + 1'b1;")], "last_in khi valid=0 cung dua con tro ve 0")
mut("ptr_fs_ignored", [("else if (frame_start)\n            wr_ptr <= '0;", "else if (1'b0)\n            wr_ptr <= '0;")], "frame_start khong dua con tro ve 0")
mut("ptr_fs_sets_1", [("else if (frame_start)\n            wr_ptr <= '0;", "else if (frame_start)\n            wr_ptr <= 1;")], "frame_start dua con tro ve 1")
mut("ptr_wrap32", [("(wr_ptr + 1'b1)", "((wr_ptr + 1'b1) & 6'd31)")], "con tro quay vong o 32")
mut("ptr_prio_swap", [(PTR_BLOCK, "        else if (valid_in && ready_in)\n            wr_ptr <= last_in ? '0 : (wr_ptr + 1'b1);\n"
                       "        else if (frame_start)\n            wr_ptr <= '0;")], "doi uu tien valid_in / frame_start", equiv="contract")
# --- doc
mut("rd_all_lanes_same", [("<= bias_reg[rd_base + i];", "<= bias_reg[rd_base];")], "moi lane doc cung 1 dia chi")
mut("rd_lane_reverse", [("<= bias_reg[rd_base + i];", "<= bias_reg[rd_base + (COUT_TILE-1-i)];")], "dao thu tu lane")
mut("rd_off_by_one", [("<= bias_reg[rd_base + i];", "<= bias_reg[rd_base + i + 1];")], "doc lech +1")
mut("rd_base_trunc5", [("<= bias_reg[rd_base + i];", "<= bias_reg[rd_base[4:0] + i];")], "mat bit cao cua rd_base")
mut("rd_base_align8", [("<= bias_reg[rd_base + i];", "<= bias_reg[{rd_base[ADDR_W-1:3], 3'b000} + i];")],
    "bo 3 bit thap cua rd_base (dung khi rd_base can theo 8)", equiv="formula")
mut("rd_bypass_write", [("rd_bias_q[i] <= bias_reg[rd_base + i];",
                         "rd_bias_q[i] <= (valid_in && (wr_ptr == rd_base + i)) ? data_in : bias_reg[rd_base + i];")],
    "doc thay du lieu dang ghi cung cycle", equiv="contract")
mut("rd_valid_const1", [("rd_valid_q <= rd_en;", "rd_valid_q <= 1'b1;")], "rd_valid luon 1")
mut("rd_valid_comb", [("assign rd_valid  = rd_valid_q;", "assign rd_valid  = rd_en;")], "rd_valid to hop (khong tre)")
mut("rd_valid_lat2", [("    logic                         rd_valid_q;", "    logic rd_valid_q;\n    logic rd_en_d;\n    always_ff @(posedge clk) rd_en_d <= rd_en;"),
                      ("rd_valid_q <= rd_en;", "rd_valid_q <= rd_en_d;")], "rd_valid tre 2 cycle")
mut("rd_no_hold", [("if (rd_en) begin\n                for", "if (1'b1) begin\n                for")], "rd_bias khong giu khi rd_en=0 (soft)")
# --- reset
mut("rst_wrptr_none", [("if (!rst_n)\n            wr_ptr <= '0;", "if (1'b0)\n            wr_ptr <= '0;")], "reset khong xoa wr_ptr")
mut("rst_rdvalid_none", [("            rd_valid_q <= 1'b0;\n            for", "            for")], "reset khong xoa rd_valid")
mut("rst_rdbias_none", [("            for (int i = 0; i < COUT_TILE; i++)\n                rd_bias_q[i] <= '0;\n        end else begin", "        end else begin")],
    "reset khong xoa rd_bias (soft)")
mut("rst_sync_wrptr", [("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n)\n            wr_ptr", "always_ff @(posedge clk) begin\n        if (!rst_n)\n            wr_ptr")],
    "reset dong bo cho wr_ptr")
mut("rst_sync_read", [("always_ff @(posedge clk or negedge rst_n) begin\n        if (!rst_n) begin\n            rd_valid_q", "always_ff @(posedge clk) begin\n        if (!rst_n) begin\n            rd_valid_q")],
    "reset dong bo cho phia doc")
mut("rst_wrptr_active_high", [("if (!rst_n)\n            wr_ptr <= '0;", "if (rst_n)\n            wr_ptr <= '0;")], "reset sai cuc")
mut("write_blocked_in_reset", [(W_IF, "if (rst_n && valid_in && ready_in)\n            bias_reg[wr_ptr] <= data_in;")],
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
    p = f"{d}/bias_mem.sv"
    open(p, "w").write(s)
    return p, note, equiv


def run(cmd, env=None, cwd=None, timeout=600):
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
        return "KILLED", ",".join(re.findall(r"bmem\w+|zz_\w+", " ".join(re.findall(r"(\w+)\s+FAIL", out)))[:3])
    soft = re.search(r"SOFT_WARNINGS=(\d+)", out)
    soft = int(soft.group(1)) if soft else 0
    return ("SOFT", f"{soft} canh bao mem") if soft else ("SURVIVED", "")


def sva(path, name):
    d = f"{WORK}/{name}/vl"
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    rc, out = run(f"verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style --top-module tb_bias -Mdir {d} -o tb "
                  f"{path} {ROOT}/sva/bias_sva.sv {TB}/sv/tb_bias.sv", timeout=600)
    if rc != 0 or not os.path.exists(f"{d}/tb"):
        return "COMPILE_ERR", out[-300:]
    nc = os.environ.get("NC", "60000")
    soft = 0
    for seed in (1, 2, 3):
        rc, o = run(f"{d}/tb +seed={seed} +ncyc={nc}")
        if "TB_DONE" not in o:
            first = [l for l in o.splitlines() if "Error" in l or "SVA" in l][:1]
            return "KILLED", (first[0][:90] if first else f"seed {seed} rc={rc}")
        m = re.search(r"soft_hold_viol=(\d+) soft_rst0_viol=(\d+)", o)
        if m and (int(m.group(1)) or int(m.group(2))):
            soft += int(m.group(1)) + int(m.group(2))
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
