#!/usr/bin/env python3
"""Mutation testing viet tay cho post_processing v4.0.
Moi mutant: sua DUNG 1 cho (old phai xuat hien dung 1 lan). Chay:
  (A) cocotb day du (co kiem tra tang trong)          -> cot 'cocotb'
  (B) cocotb PORT_ONLY=1 (chi nhin cong, nhu hop den)  -> cot 'port'
  (C) Verilator + SVA, nhieu seed                      -> cot 'sva'
Ket qua: KILLED (assert/mismatch) | SOFT (chi canh bao mem) | SURVIVED.
Dung: mutate.py <ten|all> ; bien moi truong QUICK=1 de giam cycle.
"""
import json, os, re, subprocess, sys, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RTL = f"{ROOT}/rtl/post_processing.sv"
WORK = f"{ROOT}/build/mut"
TB = f"{ROOT}/tb/post_processing"
SRC = open(RTL).read()

TIMING_DECL = """localparam int MIN_VAL = -(1 << (QUANT_OUT - 1));
    logic [4:0] rs_d, rs_dd;
    logic rb_d, se_d;
    always_ff @(posedge clk) begin
        rs_d <= requant_shift; rs_dd <= rs_d; rb_d <= relu_bypass; se_d <= skip_en;
    end"""

# (ten, [(old, new), ...], ghi chu, expected_equivalent)
M = []
def mut(name, reps, note="", equiv=False):
    M.append((name, reps, note, equiv))

# --- tang 1
mut("skip_shl_to_shr", [("skip_ext[i] <<< skip_shift", "skip_ext[i] >>> skip_shift")], "dich skip sai chieu")
mut("skip_shift_trunc4", [("skip_ext[i] <<< skip_shift;", "skip_ext[i] <<< skip_shift[3:0];")], "mat bit cao cua skip_shift")
mut("skip_zero_extend", [("skip_ext[i] = skip_in[i];", "skip_ext[i] = {25'b0, skip_in[i]};")], "mo rong 0 thay vi mo rong dau (lop BUG-ACC-01)")
mut("skip_en_ignored", [("if (skip_en)\n", "if (1'b1)\n")], "bo qua skip_en")
mut("skip_en_inverted", [("if (skip_en)\n", "if (!skip_en)\n")], "dao skip_en")
mut("skip_off_leaks_skip", [("skip_term[i] = '0; ", "skip_term[i] = skip_ext[i]; ")], "skip_en=0 van cong skip")
mut("sum_drop_bias", [("acc_in[i] + bias_in[i] + skip_term[i]", "acc_in[i] + skip_term[i]")], "mat bias")
mut("sum_sub_bias", [("acc_in[i] + bias_in[i] + skip_term[i]", "acc_in[i] - bias_in[i] + skip_term[i]")], "tru bias")
mut("sum_drop_skip", [("acc_in[i] + bias_in[i] + skip_term[i]", "acc_in[i] + bias_in[i]")], "mat skip")
mut("sum_trunc32", [("sum[i] <= acc_in[i] + bias_in[i] + skip_term[i];", "sum[i] <= $signed(32'(acc_in[i] + bias_in[i] + skip_term[i]));")], "cat sum con 32 bit (tran)")
mut("lane_rotate_acc", [("acc_in[i] + bias_in[i]", "acc_in[(i+1)%COUT_TILE] + bias_in[i]")], "lech lane acc")
mut("lane_rotate_bias", [("bias_in[i] + skip_term[i]", "bias_in[(i+1)%COUT_TILE] + skip_term[i]")], "lech lane bias")
mut("lane_rotate_skip", [("skip_ext[i] = skip_in[i];", "skip_ext[i] = skip_in[(i+1)%COUT_TILE];")], "lech lane skip")
# --- tang 2
mut("relu_bypass_ignored", [("if (relu_bypass || (sum[i] >= 0))", "if (sum[i] >= 0)")], "bo qua relu_bypass")
mut("relu_bypass_inverted", [("if (relu_bypass || (sum[i] >= 0))", "if (!relu_bypass || (sum[i] >= 0))")], "dao relu_bypass")
mut("relu_sign_bit31", [("(sum[i] >= 0)", "(sum[i][31] == 1'b0)")], "xet dau bang bit 31 thay vi 32")
mut("relu_always_on", [("if (relu_bypass || (sum[i] >= 0))", "if (sum[i] >= 0 || relu_bypass == 1'b0)")], "ReLU luon bat khi bypass=0 la dung; mutant bypass bi vo hieu nhu bo qua", equiv=False)
# --- tang 3
mut("shift_logical", [("relu_out[i] >>> requant_shift;", "relu_out[i] >> requant_shift;")], "dich logic thay vi so hoc")
mut("shift_trunc4", [("relu_out[i] >>> requant_shift;", "relu_out[i] >>> requant_shift[3:0];")], "mat bit cao requant_shift")
mut("sat_hi_off1", [("shifted[i] > MAX_VAL", "shifted[i] > MAX_VAL + 1")], "bao hoa tren lech 1")
mut("sat_lo_off1", [("shifted[i] < MIN_VAL", "shifted[i] < MIN_VAL - 1")], "bao hoa duoi lech 1")
mut("sat_hi_removed", [("if (shifted[i] > MAX_VAL)", "if (1'b0)")], "bo bao hoa tren")
mut("sat_lo_removed", [("else if (shifted[i] < MIN_VAL)", "else if (1'b0)")], "bo bao hoa duoi")
mut("max_val_126", [("localparam int MAX_VAL = (1 << (QUANT_OUT - 1)) - 1;", "localparam int MAX_VAL = (1 << (QUANT_OUT - 1)) - 2;")], "nguong tren 126")
mut("min_val_127", [("localparam int MIN_VAL = -(1 << (QUANT_OUT - 1));", "localparam int MIN_VAL = -(1 << (QUANT_OUT - 1)) + 1;")], "nguong duoi -127")
# --- valid / reset
mut("valid_lat2", [("quant_valid_out <= relu_done;", "quant_valid_out <= bias_in_done;")], "do tre valid con 2")
mut("valid_stage2_skip", [("relu_done <= bias_in_done;", "relu_done <= acc_valid_in;")], "co relu_done tre 1 thay vi 2")
mut("valid_stuck1", [("bias_in_done <= acc_valid_in;", "bias_in_done <= 1'b1;")], "valid tang 1 luon 1")
mut("rst_no_valid_out", [("            quant_valid_out <= 1'b0;\n            bias_in_done", "            bias_in_done")], "reset khong xoa quant_valid_out")
mut("rst_no_v1", [("bias_in_done    <= 1'b0;\n            relu_done", "relu_done")], "reset khong xoa bias_in_done")
mut("rst_no_v2", [("            relu_done       <= 1'b0;\n", "")], "reset khong xoa relu_done")
mut("rst_sync", [("always_ff @(posedge clk or negedge rst_n) begin", "always_ff @(posedge clk) begin")], "reset dong bo thay vi bat dong bo")
mut("rst_active_high", [("if (!rst_n) begin\n            quant_valid_out", "if (rst_n) begin\n            quant_valid_out")], "reset sai cuc")
mut("rst_no_qout_clear", [("            quant_out[i] <= '0;\n", "")], "reset khong xoa quant_out (soft)")
# --- gating
mut("stage3_ungated", [("if (relu_done) begin", "if (1'b1) begin")], "quant_out doi khi valid=0 (soft)")
mut("stage1_ungated", [("if (acc_valid_in) begin\n                for", "if (1'b1) begin\n                for")], "tang 1 khong gate (kien trong khong lo ra cong)", equiv=True)
mut("stage2_ungated", [("if (bias_in_done) begin\n                for", "if (1'b1) begin\n                for")], "tang 2 khong gate (khong lo ra cong)", equiv=True)
# --- moc doc cau hinh (REQ-SYS cfg timing)
mut("cfg_rs_N1", [("localparam int MIN_VAL = -(1 << (QUANT_OUT - 1));", TIMING_DECL), ("relu_out[i] >>> requant_shift;", "relu_out[i] >>> rs_d;")], "requant_shift lay o N+1 (som 1)")
mut("cfg_rs_N", [("localparam int MIN_VAL = -(1 << (QUANT_OUT - 1));", TIMING_DECL), ("relu_out[i] >>> requant_shift;", "relu_out[i] >>> rs_dd;")], "requant_shift lay o N (som 2)")
mut("cfg_rb_N", [("localparam int MIN_VAL = -(1 << (QUANT_OUT - 1));", TIMING_DECL), ("if (relu_bypass || (sum[i] >= 0))", "if (rb_d || (sum[i] >= 0))")], "relu_bypass lay o N (som 1)")
mut("cfg_se_Nm1", [("localparam int MIN_VAL = -(1 << (QUANT_OUT - 1));", TIMING_DECL), ("if (skip_en)\n", "if (se_d)\n")], "skip_en lay o N-1 (tre 1)")

NAMES = [m[0] for m in M]


def make(name):
    _, reps, note, equiv = next(m for m in M if m[0] == name)
    s = SRC
    for old, new in reps:
        assert s.count(old) == 1, f"{name}: '{old[:40]}' xuat hien {s.count(old)} lan"
        s = s.replace(old, new)
    d = f"{WORK}/{name}"
    os.makedirs(d, exist_ok=True)
    p = f"{d}/post_processing.sv"
    open(p, "w").write(s)
    return p, note, equiv


def run(cmd, env=None, cwd=None, timeout=600):
    e = dict(os.environ)
    e.update(env or {})
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, env=e, cwd=cwd, timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return 124, "TIMEOUT"


def cocotb(path, name, port_only):
    sb = f"{WORK}/{name}/sb_{'p' if port_only else 'f'}"
    shutil.rmtree(sb, ignore_errors=True)
    rc, out = run(f"make RTL={path} SIM_BUILD={sb} SEED=1 N_RAND={os.environ.get('NR','4000')} PORT_ONLY={1 if port_only else 0} 2>&1",
                  cwd=TB)
    if re.search(r"error:|Unable to compile|syntax error", out) and "TESTS=" not in out:
        return "COMPILE_ERR", out[-300:]
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", out)
    if not m:
        return "NO_RESULT", out[-300:]
    fails = int(m.group(3))
    soft = re.search(r"SOFT_WARNINGS=(\d+)", out)
    soft = int(soft.group(1)) if soft else 0
    if fails:
        first = re.findall(r"(\w+)\s+FAIL", out)
        return "KILLED", ",".join(first[:3])
    if soft:
        return "SOFT", f"{soft} canh bao mem"
    return "SURVIVED", ""


def sva(path, name):
    d = f"{WORK}/{name}/vl"
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    rc, out = run(f"verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style --top-module tb_post -Mdir {d} -o tb "
                  f"{path} {ROOT}/sva/post_sva.sv {TB}/sv/tb_post.sv", timeout=600)
    if rc != 0 or not os.path.exists(f"{d}/tb"):
        return "COMPILE_ERR", out[-300:]
    nc = os.environ.get("NC", "60000")
    soft = 0
    for seed in (1, 2, 3):
        rc, o = run(f"{d}/tb +seed={seed} +ncyc={nc}")
        if "TB_DONE" not in o:
            first = [l for l in o.splitlines() if "Assertion failed" in l or "Error" in l][:1]
            return "KILLED", (first[0][:90] if first else f"seed {seed} rc={rc}")
        m = re.search(r"soft_hold_viol=(\d+) soft_rst0_viol=(\d+)", o)
        if m and (int(m.group(1)) or int(m.group(2))):
            soft += int(m.group(1)) + int(m.group(2))
    if soft:
        return "SOFT", f"{soft} vi pham mem"
    return "SURVIVED", ""


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    part = sys.argv[2] if len(sys.argv) > 2 else "all"     # cocotb | sva | all
    names = NAMES if which == "all" else which.split(",")
    resf = os.environ.get("RESF", f"{WORK}/results.json")
    res = json.load(open(resf)) if os.path.exists(resf) else {}
    for n in names:
        p, note, equiv = make(n)
        r = res.get(n, {"note": note, "equiv_expected": equiv})
        if part in ("all", "cocotb"):
            r["cocotb"] = cocotb(p, n, False)
            r["port"] = cocotb(p, n, True)
        if part in ("all", "sva"):
            r["sva"] = sva(p, n)
        res[n] = r
        print(f"{n:22s} cocotb={r.get('cocotb',('-',))[0]:10s} port={r.get('port',('-',))[0]:10s} sva={r.get('sva',('-',))[0]:10s} | {note}", flush=True)
        json.dump(res, open(resf, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    os.makedirs(WORK, exist_ok=True)
    main()
