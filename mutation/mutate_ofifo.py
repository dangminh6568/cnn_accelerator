#!/usr/bin/env python3
"""Mutation testing viet tay cho output_fifo v4.0 (moi mutant sua DUNG 1 cho; old phai xuat hien dung 1 lan).
  python3 mutate_ofifo.py all|name1,name2 [cocotb|sva|sys|all]      ho tro RESF=<file ket qua>, NR=<N_RAND>, NC=<so cycle SV>
Cot: cocotb (day du), port (cocotb chi nhin cong), sva (Verilator don vi), sys (Verilator tich hop control_fsm + FIFO, OI-07)."""
import json, os, re, subprocess, sys, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RTL = f"{ROOT}/rtl/output_fifo.sv"
WORK = f"{ROOT}/build/mutO"
TB = f"{ROOT}/tb/output_fifo"
SRC = open(RTL).read()
VLSED = r"""sed -E "s/fifo_mem <= '0;/for (int zi = 0; zi < OFIFO_DEPTH; zi++) fifo_mem[zi] <= '0;/" """

M = []
def mut(name, reps, note="", equiv=None):
    M.append((name, reps, note, equiv))

RST_BLK = "        wr_ptr   <= 0;\n        rd_ptr   <= 0;\n        fifo_mem <= '0;\n        count    <= 0;\n        ofifo_overflow <= 0;\n    end else begin\n        if(soft_reset) begin"
SOFT_BLK = "            wr_ptr   <= 0;\n            rd_ptr   <= 0;\n            fifo_mem <= '0;\n            count    <= 0;\n            ofifo_overflow <= 0;\n        end else begin"
WRITE = "            if (wr_en) begin\n                    fifo_mem[wr_ptr] <= packed_in;\n                    wr_ptr <= wr_ptr + 1;\n                end"
READ = "            if(rd_en)begin\n                    rd_ptr <= rd_ptr + 1;\n                end"
OVF = "            if (valid_in && (count == OFIFO_DEPTH)) begin\n                ofifo_overflow <= 1'b1;\n            end"

# ---- dieu kien ghi / doc
mut("wr_en_le", [("assign wr_en = (count < OFIFO_DEPTH)  && valid_in;", "assign wr_en = (count <= OFIFO_DEPTH)  && valid_in;")], "ghi duoc khi count = 16 (tran)")
mut("wr_en_lt15", [("assign wr_en = (count < OFIFO_DEPTH)  && valid_in;", "assign wr_en = (count < OFIFO_DEPTH - 1)  && valid_in;")], "chi nhan toi 15 word")
mut("wr_en_no_valid", [("assign wr_en = (count < OFIFO_DEPTH)  && valid_in;", "assign wr_en = (count < OFIFO_DEPTH);")], "ghi khong can valid_in")
mut("wr_en_full_if_rd", [("assign wr_en = (count < OFIFO_DEPTH)  && valid_in;", "assign wr_en = ((count < OFIFO_DEPTH) || rd_en)  && valid_in;")], "ghi khi day neu cung cycle co doc")
mut("rd_en_no_valid", [("assign rd_en = valid_out && ready_out;", "assign rd_en = ready_out;")], "doc ca khi rong")
mut("rd_en_no_ready", [("assign rd_en = valid_out && ready_out;", "assign rd_en = valid_out;")], "doc khong can ready_out")
mut("rd_en_inverted", [("assign rd_en = valid_out && ready_out;", "assign rd_en = valid_out && !ready_out;")], "ready_out sai cuc")
# ---- con tro / bo nho
mut("wptr_inc2", [("wr_ptr <= wr_ptr + 1;", "wr_ptr <= wr_ptr + 2;")], "wr_ptr tang 2")
mut("rptr_inc2", [("rd_ptr <= rd_ptr + 1;", "rd_ptr <= rd_ptr + 2;")], "rd_ptr tang 2")
mut("rptr_no_inc", [(READ, "            if(rd_en)begin\n                end")], "rd_ptr khong tang")
mut("wptr_no_inc", [("                    wr_ptr <= wr_ptr + 1;\n", "")], "wr_ptr khong tang")
mut("wr_at_rdptr", [("fifo_mem[wr_ptr] <= packed_in;", "fifo_mem[rd_ptr] <= packed_in;")], "ghi tai rd_ptr")
mut("wr_at_wrptr_p1", [("fifo_mem[wr_ptr] <= packed_in;", "fifo_mem[wr_ptr + 4'd1] <= packed_in;")], "ghi lech +1")
mut("rd_data_ptr_p1", [("assign data_out = fifo_mem [rd_ptr];", "assign data_out = fifo_mem [rd_ptr + 4'd1];")], "doc lech +1")
mut("rd_data_wrptr", [("assign data_out = fifo_mem [rd_ptr];", "assign data_out = fifo_mem [wr_ptr];")], "doc theo wr_ptr")
mut("rd_data_newest", [("assign data_out = fifo_mem [rd_ptr];", "assign data_out = fifo_mem [wr_ptr - 4'd1];")], "tra word moi nhat (LIFO)")
mut("wptr_wrap15", [("wr_ptr <= wr_ptr + 1;", "wr_ptr <= (wr_ptr == 4'd14) ? 4'd0 : wr_ptr + 1;")], "wr_ptr quay vong o 15")
mut("rptr_wrap15", [("rd_ptr <= rd_ptr + 1;", "rd_ptr <= (rd_ptr == 4'd14) ? 4'd0 : rd_ptr + 1;")], "rd_ptr quay vong o 15")
mut("write_lane_rev", [("assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = data_in[i];", "assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = data_in[COUT_TILE-1-i];")], "dao thu tu lane")
mut("write_lane_swap01", [("assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = data_in[i];", "assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = data_in[i ^ 1];")], "doi cho lane 0/1 (2/3...)")
mut("write_lane7_zero", [("assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = data_in[i];", "assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = (i == 7) ? '0 : data_in[i];")], "lane 7 bi xoa")
mut("write_lane0_msb_lost", [("assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = data_in[i];", "assign packed_in [(i*QUANT_OUT) +: QUANT_OUT] = (i == 0) ? {1'b0, data_in[i][6:0]} : data_in[i];")], "bit dau lane 0 mat")
# ---- count
mut("count_up_always", [("if(wr_en && !rd_en) begin\n                count <= count + 1;\n            end", "if(wr_en) begin\n                count <= count + 1;\n            end")], "count tang ca khi vua ghi vua doc")
mut("count_dn_always", [("if(!wr_en && rd_en) begin\n                count <= count - 1;\n            end", "if(rd_en) begin\n                count <= count - 1;\n            end")], "count giam ca khi vua ghi vua doc")
mut("count_no_dn", [("            if(!wr_en && rd_en) begin\n                count <= count - 1;\n            end\n", "")], "count khong giam")
mut("count_no_up", [("            if(wr_en && !rd_en) begin\n                count <= count + 1;\n            end\n", "")], "count khong tang")
mut("count_up2", [("count <= count + 1;", "count <= count + 2;")], "count tang 2")
mut("count_dn_swap_cond", [("if(!wr_en && rd_en) begin", "if(!wr_en && rd_en && count != 5'd1) begin")], "count khong ve 0 khi doc word cuoi")
# ---- overflow
mut("ovf_not_sticky", [(OVF, "            ofifo_overflow <= (valid_in && (count == OFIFO_DEPTH));")], "overflow khong sticky")
mut("ovf_ge15", [("if (valid_in && (count == OFIFO_DEPTH)) begin", "if (valid_in && (count >= OFIFO_DEPTH - 1)) begin")], "overflow dat khi count >= 15")
mut("ovf_no_valid", [("if (valid_in && (count == OFIFO_DEPTH)) begin", "if (count == OFIFO_DEPTH) begin")], "overflow dat khi day du khong ghi")
mut("ovf_never", [(OVF, "")], "overflow khong bao gio dat")
mut("ovf_if_rd", [("if (valid_in && (count == OFIFO_DEPTH)) begin", "if (valid_in && (count == OFIFO_DEPTH) && !ready_out) begin")], "overflow khong dat khi cung cycle co ready_out")
mut("ovf_on_any_rej", [("if (valid_in && (count == OFIFO_DEPTH)) begin", "if (valid_in && !wr_en && count != 0) begin")], "tuong duong ban dau (control)", equiv="structural")
# ---- soft_reset
mut("soft_no_ptr", [(SOFT_BLK, "            fifo_mem <= '0;\n            count    <= 0;\n            ofifo_overflow <= 0;\n        end else begin")], "soft_reset khong xoa con tro")
mut("soft_no_wptr", [(SOFT_BLK, "            rd_ptr   <= 0;\n            fifo_mem <= '0;\n            count    <= 0;\n            ofifo_overflow <= 0;\n        end else begin")], "soft_reset khong xoa wr_ptr")
mut("soft_no_rptr", [(SOFT_BLK, "            wr_ptr   <= 0;\n            fifo_mem <= '0;\n            count    <= 0;\n            ofifo_overflow <= 0;\n        end else begin")], "soft_reset khong xoa rd_ptr")
mut("soft_no_mem", [(SOFT_BLK, "            wr_ptr   <= 0;\n            rd_ptr   <= 0;\n            count    <= 0;\n            ofifo_overflow <= 0;\n        end else begin")], "soft_reset khong xoa noi dung (REQ-OFIFO-06)")
mut("soft_no_count", [(SOFT_BLK, "            wr_ptr   <= 0;\n            rd_ptr   <= 0;\n            fifo_mem <= '0;\n            ofifo_overflow <= 0;\n        end else begin")], "soft_reset khong xoa count")
mut("soft_no_ovf", [(SOFT_BLK, "            wr_ptr   <= 0;\n            rd_ptr   <= 0;\n            fifo_mem <= '0;\n            count    <= 0;\n        end else begin")], "soft_reset khong xoa overflow")
mut("soft_ignored", [("        if(soft_reset) begin", "        if(1'b0) begin")], "soft_reset bi bo qua")
mut("soft_always", [("        if(soft_reset) begin", "        if(soft_reset || count == OFIFO_DEPTH) begin")], "soft_reset ngam khi day")
mut("soft_after_write", [("        if(soft_reset) begin", "        if(soft_reset && !valid_in) begin")], "ghi uu tien hon soft_reset")
mut("soft_after_read", [("        if(soft_reset) begin", "        if(soft_reset && !rd_en) begin")], "doc uu tien hon soft_reset")
mut("soft_inverted", [("        if(soft_reset) begin", "        if(!soft_reset) begin")], "soft_reset sai cuc")
mut("soft_keeps_ovf_if_full", [(SOFT_BLK, "            wr_ptr   <= 0;\n            rd_ptr   <= 0;\n            fifo_mem <= '0;\n            count    <= 0;\n            ofifo_overflow <= (valid_in && count == OFIFO_DEPTH);\n        end else begin")], "soft_reset + ghi tu choi dat overflow")
# ---- reset khong dong bo
mut("rst_no_wptr", [("    if(!rst_n) begin\n        wr_ptr   <= 0;\n", "    if(!rst_n) begin\n")], "reset khong xoa wr_ptr")
mut("rst_no_rptr", [("        rd_ptr   <= 0;\n        fifo_mem <= '0;\n        count    <= 0;\n        ofifo_overflow <= 0;\n    end else begin", "        fifo_mem <= '0;\n        count    <= 0;\n        ofifo_overflow <= 0;\n    end else begin")], "reset khong xoa rd_ptr")
mut("rst_no_mem", [("        fifo_mem <= '0;\n        count    <= 0;\n        ofifo_overflow <= 0;\n    end else begin", "        count    <= 0;\n        ofifo_overflow <= 0;\n    end else begin")], "reset khong xoa noi dung (internal)")
mut("rst_no_count", [("        count    <= 0;\n        ofifo_overflow <= 0;\n    end else begin", "        ofifo_overflow <= 0;\n    end else begin")], "reset khong xoa count")
mut("rst_no_ovf", [("        ofifo_overflow <= 0;\n    end else begin", "    end else begin")], "reset khong xoa overflow")
mut("rst_sync", [("always_ff @(posedge clk or negedge rst_n) begin", "always_ff @(posedge clk) begin")], "reset dong bo")
mut("rst_never", [("    if(!rst_n) begin\n        wr_ptr", "    if(rst_n === 1'bx) begin\n        wr_ptr")], "reset khong bao gio (X)")
# ---- co trang thai
mut("af_ge6", [("assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL);", "assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL - 1);")], "almost_full tai 6 (an toan hon, kiem cung phai bat)")
mut("af_ge8", [("assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL);", "assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL + 1);")], "almost_full tai 8 (tran o he thong)")
mut("af_gt7", [("assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL);", "assign ofifo_almost_full = (count > OFIFO_DEPTH -PIPE_DELAY_TOTAL);")], "almost_full dung > 7")
mut("af_eq7", [("assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL);", "assign ofifo_almost_full = (count == OFIFO_DEPTH -PIPE_DELAY_TOTAL);")], "almost_full dung == 7")
mut("af_full_only", [("assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL);", "assign ofifo_almost_full = (count == OFIFO_DEPTH);")], "almost_full chi khi day")
mut("af_lt", [("assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL);", "assign ofifo_almost_full = (count < OFIFO_DEPTH -PIPE_DELAY_TOTAL);")], "almost_full dao cuc")
mut("af_hysteresis", [("assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL);", "assign ofifo_almost_full = (count >= OFIFO_DEPTH -PIPE_DELAY_TOTAL) && !ofifo_empty && !rd_en;")], "almost_full tat khi dang doc")
mut("pipe_param_8", [("parameter PIPE_DELAY_TOTAL =  9", "parameter PIPE_DELAY_TOTAL =  8")], "PIPE_DELAY_TOTAL mac dinh 8")
mut("pipe_param_10", [("parameter PIPE_DELAY_TOTAL =  9", "parameter PIPE_DELAY_TOTAL = 10")], "PIPE_DELAY_TOTAL mac dinh 10")
mut("valid_out_gt1", [("assign valid_out = (count != 0); ", "assign valid_out = (count > 1); ")], "valid_out chi khi count > 1")
mut("valid_out_wr_gt_rd", [("assign valid_out = (count != 0); ", "assign valid_out = (wr_ptr != rd_ptr); ")], "valid_out theo con tro (sai khi day)")
mut("empty_le1", [("assign ofifo_empty = (count ==0);", "assign ofifo_empty = (count <= 1);")], "empty khi count <= 1")
mut("empty_const0", [("assign ofifo_empty = (count ==0);", "assign ofifo_empty = 1'b0;")], "empty luon 0")
mut("empty_ptr_eq", [("assign ofifo_empty = (count ==0);", "assign ofifo_empty = (wr_ptr == rd_ptr);")], "empty theo con tro (sai khi day)")
mut("data_out_reg", [("assign data_out = fifo_mem [rd_ptr];", "assign data_out = (count == 0) ? '0 : fifo_mem [rd_ptr];")], "data_out = 0 khi rong (nghiem hon spec)", equiv="contract")
mut("data_out_gated_ready", [("assign data_out = fifo_mem [rd_ptr];", "assign data_out = ready_out ? fifo_mem [rd_ptr] : '0;")], "data_out phu thuoc ready_out (duong to hop vao-ra)")
mut("valid_out_comb_in", [("assign valid_out = (count != 0); ", "assign valid_out = (count != 0) || valid_in; ")], "valid_out co bypass tu valid_in")

NAMES = [m[0] for m in M]


def make(name):
    _, reps, note, equiv = next(m for m in M if m[0] == name)
    s = SRC
    for old, new in reps:
        assert s.count(old) == 1, f"{name}: '{old[:50]}' xuat hien {s.count(old)} lan"
        s = s.replace(old, new)
    d = f"{WORK}/{name}"
    os.makedirs(d, exist_ok=True)
    p = f"{d}/output_fifo.sv"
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
    rc, out = run(f"make RTL={path} SIM_BUILD={sb} SEED=1 FAST=1 N_RAND={os.environ.get('NR', '4000')} PORT_ONLY={1 if port_only else 0} 2>&1", cwd=TB)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", out)
    if not m:
        return "COMPILE_ERR", out[-300:]
    if int(m.group(3)):
        return "KILLED", ",".join(re.findall(r"ofifo\w+", " ".join(re.findall(r"(\w+)\s+FAIL", out)))[:3])
    return "SURVIVED", ""


def vl_build(path, name, top, srcs, tag):
    d = f"{WORK}/{name}/{tag}"
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    vlsrc = f"{d}/output_fifo_vl.sv"
    run(f"{VLSED} {path} > {vlsrc}")
    rc, out = run(f"verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module {top} -Mdir {d} -o tb "
                  f"{vlsrc} {srcs}", timeout=1200)
    return d, rc, out


def sva(path, name):
    d, rc, out = vl_build(path, name, "tb_ofifo", f"{ROOT}/sva/ofifo_sva.sv {TB}/sv/tb_ofifo.sv", "vl")
    if rc != 0 or not os.path.exists(f"{d}/tb"):
        return "COMPILE_ERR", out[-300:]
    nc = os.environ.get("NC", "60000")
    res = ("SURVIVED", "")
    for seed in (1, 2, 3):
        rc, o = run(f"{d}/tb +seed={seed} +ncyc={nc}")
        if "TB_DONE" not in o:
            first = [l for l in o.splitlines() if "Error" in l or "SVA" in l][:1]
            res = ("KILLED", (first[0][:90] if first else f"seed {seed} rc={rc}"))
            break
    shutil.rmtree(d, ignore_errors=True)
    return res


def sysrun(path, name):
    d, rc, out = vl_build(path, name, "tb_sys", f"{ROOT}/rtl/control_fsm.sv {TB}/sv/tb_sys.sv", "vs")
    if rc != 0 or not os.path.exists(f"{d}/tb"):
        return "COMPILE_ERR", out[-300:]
    res = ("SURVIVED", "")
    for seed in (1, 2):
        rc, o = run(f"{d}/tb +seed={seed} +nlayers=200")
        if "SYS_DONE" not in o:
            first = [l for l in o.splitlines() if "SYS" in l or "Error" in l][:1]
            res = ("KILLED", (first[0][:90] if first else f"seed {seed} rc={rc}"))
            break
    shutil.rmtree(d, ignore_errors=True)
    return res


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
        if part in ("all", "sys"):
            r["sys"] = sysrun(p, n)
        res[n] = r
        print(f"{n:24s} cocotb={r.get('cocotb', ('-',))[0]:9s} port={r.get('port', ('-',))[0]:9s} sva={r.get('sva', ('-',))[0]:9s} "
              f"sys={r.get('sys', ('-',))[0]:9s} {'['+str(equiv)+'] ' if equiv else ''}| {note}", flush=True)
        json.dump(res, open(resf, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    os.makedirs(WORK, exist_ok=True)
    main()
