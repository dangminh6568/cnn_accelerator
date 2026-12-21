#!/usr/bin/env python3
"""Mutation testing viet tay cho control_fsm v4.0 (moi mutant sua DUNG 1 cho; old phai xuat hien dung 1 lan).
  python3 mutate_fsm.py all|name1,name2 [cocotb|sva|all]      ho tro RESF=<file ket qua>, NR=<N_RAND>, NC=<so cycle SV>
Ket qua moi mutant: KILLED | SOFT (chi kiem mem) | SURVIVED | COMPILE_ERR.
Cot: cocotb (day du), port (cocotb chi nhin cong), sva (Verilator)."""
import json, os, re, subprocess, sys, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RTL = f"{ROOT}/rtl/control_fsm.sv"
WORK = f"{ROOT}/build/mutf"
TB = f"{ROOT}/tb/control_fsm"
SRC = open(RTL).read()

M = []
def mut(name, reps, note="", equiv=None):
    """equiv: None = ky vong bi bat; 'contract' = tuong duong trong hop dong; 'redundant' = du thua cau truc (khong quan sat duoc)."""
    M.append((name, reps, note, equiv))

TERN = "fsm_d = cfg_skip_en ? S_LOAD_SKIP : S_RUN;"
# --- chuyen trang thai
mut("idle_no_fs", [("S_IDLE:        if (frame_start)       fsm_d", "S_IDLE:        if (1'b1)       fsm_d")], "roi S_IDLE khong can frame_start")
mut("idle_fs_inverted", [("S_IDLE:        if (frame_start)       fsm_d", "S_IDLE:        if (!frame_start)       fsm_d")], "frame_start sai cuc")
mut("lw_no_wait", [("if (weight_load_done)  fsm_d", "if (1'b1)  fsm_d")], "S_LOAD_WEIGHT khong cho weight_load_done")
mut("lw_uses_bias_done", [("if (weight_load_done)  fsm_d", "if (bias_load_done)  fsm_d")], "S_LOAD_WEIGHT cho nham bias_load_done")
mut("lb_no_wait", [("if (bias_load_done)    fsm_d", "if (1'b1)    fsm_d")], "S_LOAD_BIAS khong cho bias_load_done")
mut("lb_uses_weight_done", [("if (bias_load_done)    fsm_d", "if (weight_load_done)    fsm_d")], "S_LOAD_BIAS cho nham weight_load_done")
mut("lb_ignores_skip_en", [(TERN, "fsm_d = S_RUN;")], "S_LOAD_BIAS bo qua cfg_skip_en (khong bao gio vao S_LOAD_SKIP)")
mut("lb_skip_always", [(TERN, "fsm_d = S_LOAD_SKIP;")], "luon vao S_LOAD_SKIP (REQ-FSM-09)")
mut("lb_skip_inverted", [(TERN, "fsm_d = !cfg_skip_en ? S_LOAD_SKIP : S_RUN;")], "cfg_skip_en sai cuc")
mut("ls_no_wait", [("if (skip_load_done)    fsm_d", "if (1'b1)    fsm_d")], "S_LOAD_SKIP khong cho skip_load_done")
mut("ls_uses_bias_done", [("if (skip_load_done)    fsm_d", "if (bias_load_done)    fsm_d")], "S_LOAD_SKIP cho nham bias_load_done")
mut("ls_to_drain", [("if (skip_load_done)    fsm_d = S_RUN;", "if (skip_load_done)    fsm_d = S_LOAD_BIAS;")], "S_LOAD_SKIP quay lai S_LOAD_BIAS")
mut("lw_to_run", [("if (weight_load_done)  fsm_d = S_LOAD_BIAS;", "if (weight_load_done)  fsm_d = S_RUN;")], "bo qua nap bias")
mut("run_exit_no_oy", [("(oy_cnt_q == cfg_out_h - 1))", "1'b1)")], "thoat S_RUN khong xet oy")
mut("run_exit_no_ox", [("(ox_cnt_q == cfg_out_w - 1) &&", "1'b1 &&")], "thoat S_RUN khong xet ox")
mut("run_exit_no_cout", [("(cout_tile_cnt_q == cfg_num_cout_tiles - 1) &&\n                          (ox_cnt_q", "1'b1 &&\n                          (ox_cnt_q")], "thoat S_RUN khong xet cout_tile")
mut("run_exit_no_lastk", [("S_RUN:         if (!s_run_stall && last_in_kernel &&", "S_RUN:         if (!s_run_stall && 1'b1 &&")], "thoat S_RUN khong xet last_in_kernel")
mut("run_exit_ignores_stall", [("S_RUN:         if (!s_run_stall && last_in_kernel &&", "S_RUN:         if (last_in_kernel &&")], "thoat S_RUN ca khi dang stall (tap cuoi chua phat)")
mut("drain_short", [("drain_cnt_q == PIPE_DELAY_TOTAL) fsm_d", "drain_cnt_q == PIPE_DELAY_TOTAL - 1) fsm_d")], "S_DRAIN ngan 1 cycle (REQ-FSM-06)")
mut("drain_long", [("drain_cnt_q == PIPE_DELAY_TOTAL) fsm_d", "drain_cnt_q == PIPE_DELAY_TOTAL + 1) fsm_d")], "S_DRAIN dai them 1 cycle")
mut("drain_no_inc", [("drain_cnt_d = drain_cnt_q + 1'b1;", "drain_cnt_d = drain_cnt_q;")], "drain_cnt khong tang (treo)")
mut("done_to_lw", [("S_DONE:                               fsm_d = S_IDLE;", "S_DONE:                               fsm_d = S_LOAD_WEIGHT;")], "S_DONE sang thang S_LOAD_WEIGHT")
mut("done_stuck", [("S_DONE:                               fsm_d = S_IDLE;", "S_DONE:                               fsm_d = S_DONE;")], "S_DONE khong thoat")
# --- dau ra trang thai
mut("busy_idle_1", [("busy            = '0;\n        tap_rd_en       = '0;", "busy            = '1;\n        tap_rd_en       = '0;")], "busy = 1 o S_IDLE")
mut("busy_lw_0", [("S_LOAD_WEIGHT : begin\n        busy = '1;", "S_LOAD_WEIGHT : begin\n        busy = '0;")], "busy = 0 o S_LOAD_WEIGHT")
mut("busy_lb_0", [("S_LOAD_BIAS : begin\n        busy = '1;", "S_LOAD_BIAS : begin\n        busy = '0;")], "busy = 0 o S_LOAD_BIAS")
mut("busy_ls_0", [("S_LOAD_SKIP : begin\n        busy = '1;", "S_LOAD_SKIP : begin\n        busy = '0;")], "busy = 0 o S_LOAD_SKIP (REQ-FSM-07)")
mut("busy_run_0", [("S_RUN : begin\n        busy = 1;", "S_RUN : begin\n        busy = 0;")], "busy = 0 o S_RUN")
mut("busy_drain_0", [("S_DRAIN : begin\n        busy        = 1;", "S_DRAIN : begin\n        busy        = 0;")], "busy = 0 o S_DRAIN")
mut("busy_done_1", [("done = 1;\n        busy = 0;", "done = 1;\n        busy = 1;")], "busy = 1 o S_DONE")
mut("done_never", [("done = 1;\n        busy = 0;", "done = 0;\n        busy = 0;")], "done khong bao gio len")
mut("done_in_drain", [("busy        = 1;\n        drain_cnt_d = drain_cnt_q + 1'b1;", "busy        = 1;\n        done        = (drain_cnt_q == PIPE_DELAY_TOTAL);\n        drain_cnt_d = drain_cnt_q + 1'b1;")], "done som 1 cycle (o cuoi S_DRAIN)")
# --- bo dem
mut("cin_wrap_off", [("if (cin_tile_cnt_q == cfg_num_cin_tiles - 1) begin\n                cin_tile_cnt_d = 0;", "if (cin_tile_cnt_q == cfg_num_cin_tiles) begin\n                cin_tile_cnt_d = 0;")], "cin_tile quay vong sai (so tile)")
mut("cin_wrap_m2", [("if (cin_tile_cnt_q == cfg_num_cin_tiles - 1) begin\n                cin_tile_cnt_d = 0;", "if (cin_tile_cnt_q == cfg_num_cin_tiles - 2) begin\n                cin_tile_cnt_d = 0;")], "cin_tile quay vong som 1")
mut("kx_wrap_off", [("if (kx_cnt_q == cfg_kernel_size - 1) begin", "if (kx_cnt_q == cfg_kernel_size) begin")], "kx quay vong sai")
mut("ky_wrap_off", [("if (ky_cnt_q == cfg_kernel_size - 1) begin", "if (ky_cnt_q == cfg_kernel_size) begin")], "ky quay vong sai")
mut("cout_wrap_off", [("if (cout_tile_cnt_q == cfg_num_cout_tiles - 1) begin", "if (cout_tile_cnt_q == cfg_num_cout_tiles) begin")], "cout_tile quay vong sai")
mut("ox_wrap_off", [("if (ox_cnt_q == cfg_out_w - 1) begin", "if (ox_cnt_q == cfg_out_w) begin")], "ox quay vong sai")
mut("cout_no_inc", [("cout_tile_cnt_d = cout_tile_cnt_q + 1'b1;", "cout_tile_cnt_d = cout_tile_cnt_q;")], "cout_tile khong tang")
mut("ox_inc2", [("ox_cnt_d        = ox_cnt_q + 1'b1;", "ox_cnt_d        = ox_cnt_q + 2'd2;")], "ox tang 2")
mut("oy_no_inc", [("oy_cnt_d = oy_cnt_q + 1'b1;", "oy_cnt_d = oy_cnt_q;")], "oy khong tang")
mut("kx_inc_ky", [("kx_cnt_d       = kx_cnt_q + 1'b1;", "kx_cnt_d       = kx_cnt_q + 1'b1;\n                ky_cnt_d       = ky_cnt_q;")], "no-op (kiem soat bench)", equiv="redundant")
mut("kx_no_reset", [("kx_cnt_d = '0;\n                    ky_cnt_d", "kx_cnt_d = kx_cnt_q;\n                    ky_cnt_d")], "kx khong ve 0 khi sang ky")
mut("ky_no_reset", [("\n                        ky_cnt_d        = '0;\n                        cout_tile", "\n                        ky_cnt_d        = ky_cnt_q;\n                        cout_tile")], "ky khong ve 0 khi sang cout_tile")
mut("cin_no_reset", [("cin_tile_cnt_d = 0;\n                kx_cnt_d", "cin_tile_cnt_d = cin_tile_cnt_q + 1'b1;\n                kx_cnt_d")], "cin_tile khong ve 0")
mut("idle_no_reset_oy", [("        oy_cnt_d        = '0;\n        kx_cnt_d        = '0;", "        kx_cnt_d        = '0;")], "S_IDLE khong xoa oy")
mut("idle_no_reset_ox", [("        ox_cnt_d        = '0;\n        oy_cnt_d        = '0;", "        oy_cnt_d        = '0;")], "S_IDLE khong xoa ox (ox da ve 0 khi ket thuc layer)", equiv="redundant")
mut("idle_no_reset_ky", [("        ky_cnt_d        = '0;\n        drain_cnt_d     = '0;\n        busy", "        drain_cnt_d     = '0;\n        busy")], "S_IDLE khong xoa ky (da 0 khi ket thuc layer)", equiv="redundant")
mut("idle_no_reset_drain", [("        drain_cnt_d     = '0;\n        busy            = '0;", "        busy            = '0;")], "S_IDLE khong xoa drain_cnt (S_DONE da xoa)", equiv="redundant")
# --- stall
mut("stall_af_anywhere", [("(at_group_boundary && ofifo_almost_full) ||", "(ofifo_almost_full) ||")], "almost_full chan o MOI cycle (REQ-FSM-05)")
mut("stall_af_ignored", [("(at_group_boundary && ofifo_almost_full) ||", "1'b0 ||")], "bo qua almost_full")
mut("stall_wr_ignored", [("|| (!window_ready);", "|| 1'b0;")], "bo qua window_ready")
mut("stall_wr_boundary_only", [("|| (!window_ready);", "|| (at_group_boundary && !window_ready);")], "window_ready chi xet o ranh gioi group")
mut("stall_wr_inverted", [("|| (!window_ready);", "|| (window_ready);")], "window_ready sai cuc")
mut("boundary_no_ky", [("(cin_tile_cnt_q == 0 && kx_cnt_q == 0 && ky_cnt_q == 0);", "(cin_tile_cnt_q == 0 && kx_cnt_q == 0);")], "ranh gioi group thieu ky (stall moi hang kernel)")
mut("boundary_no_cin", [("(cin_tile_cnt_q == 0 && kx_cnt_q == 0 && ky_cnt_q == 0);", "(kx_cnt_q == 0 && ky_cnt_q == 0);")], "ranh gioi group thieu cin_tile")
# --- co tre
mut("pipe_tree_4", [("parameter int PIPE_DELAY_TREE  = 5,", "parameter int PIPE_DELAY_TREE  = 4,")], "PIPE_DELAY_TREE = 4")
mut("pipe_tree_6", [("parameter int PIPE_DELAY_TREE  = 5,", "parameter int PIPE_DELAY_TREE  = 6,")], "PIPE_DELAY_TREE = 6")
mut("pipe_total_8", [("parameter int PIPE_DELAY_TOTAL = 9,", "parameter int PIPE_DELAY_TOTAL = 8,")], "PIPE_DELAY_TOTAL = 8")
mut("pipe_total_10", [("parameter int PIPE_DELAY_TOTAL = 9,", "parameter int PIPE_DELAY_TOTAL = 10,")], "PIPE_DELAY_TOTAL = 10")
mut("first_not_gated", [("assign first_pipe_d[0] = tap_rd_en && first_in_kernel;", "assign first_pipe_d[0] = first_in_kernel;")], "first khong cong boi tap_rd_en")
mut("last_not_gated", [("assign last_pipe_d[0] = tap_rd_en && last_in_kernel;", "assign last_pipe_d[0] = last_in_kernel;")], "last khong cong boi tap_rd_en")
mut("first_no_cin", [("(kx_cnt_q == 0) &&\n                         (cin_tile_cnt_q == 0);", "(kx_cnt_q == 0);")], "first_in_kernel thieu cin_tile")
mut("first_no_kx", [("(ky_cnt_q == 0) &&\n                         (kx_cnt_q == 0) &&", "(ky_cnt_q == 0) &&")], "first_in_kernel thieu kx")
mut("first_no_ky", [("assign first_in_kernel = (ky_cnt_q == 0) &&\n                         (kx_cnt_q == 0) &&", "assign first_in_kernel = (kx_cnt_q == 0) &&")], "first_in_kernel thieu ky")
mut("last_no_cin", [("(kx_cnt_q       == cfg_kernel_size - 1) &&\n                        (cin_tile_cnt_q == cfg_num_cin_tiles - 1);", "(kx_cnt_q       == cfg_kernel_size - 1);")], "last_in_kernel thieu cin_tile")
mut("last_no_kx", [("assign last_in_kernel = (ky_cnt_q       == cfg_kernel_size - 1) &&\n                        (kx_cnt_q       == cfg_kernel_size - 1) &&", "assign last_in_kernel = (ky_cnt_q       == cfg_kernel_size - 1) &&")], "last_in_kernel thieu kx")
mut("last_no_ky", [("assign last_in_kernel = (ky_cnt_q       == cfg_kernel_size - 1) &&\n                        (kx_cnt_q", "assign last_in_kernel = (kx_cnt_q")], "last_in_kernel thieu ky")
mut("bias_en_from_first", [("bias_rd_en    = last_pipe_q[PIPE_DELAY_TREE-1];", "bias_rd_en    = first_pipe_q[PIPE_DELAY_TREE-1];")], "bias_rd_en lay tu co first")
mut("bias_en_early", [("bias_rd_en    = last_pipe_q[PIPE_DELAY_TREE-1];", "bias_rd_en    = last_pipe_q[PIPE_DELAY_TREE-2];")], "bias_rd_en som 1 cycle")
mut("last_acc_early", [("last_in_acc   = last_pipe_q[PIPE_DELAY_TREE-1];", "last_in_acc   = last_pipe_q[PIPE_DELAY_TREE-2];")], "last_in_acc som 1 cycle")
mut("first_acc_early", [("first_in_acc  = first_pipe_q[PIPE_DELAY_TREE-1];", "first_in_acc  = first_pipe_q[PIPE_DELAY_TREE-2];")], "first_in_acc som 1 cycle")
mut("bias_base_no_delay", [("BADDR_W'(delay_cout_cnt_bias_q[PIPE_DELAY_TREE-1] * COUT_TILE)", "BADDR_W'(cout_tile_cnt_q * COUT_TILE)")], "bias_rd_base khong tre")
mut("bias_base_early", [("delay_cout_cnt_bias_q[PIPE_DELAY_TREE-1] * COUT_TILE", "delay_cout_cnt_bias_q[PIPE_DELAY_TREE-2] * COUT_TILE")], "bias_rd_base som 1 cycle")
mut("bias_base_x4", [("delay_cout_cnt_bias_q[PIPE_DELAY_TREE-1] * COUT_TILE", "delay_cout_cnt_bias_q[PIPE_DELAY_TREE-1] * (COUT_TILE/2)")], "bias_rd_base nhan 4 thay vi 8")
mut("bias_base_cap", [("BADDR_W'(delay_cout_cnt_bias_q[PIPE_DELAY_TREE-1] * COUT_TILE)", "BADDR_W'(delay_cout_cnt_bias_q[PIPE_DELAY_TREE-1] * COUT_TILE) & 6'd31")], "bias_rd_base cat o 31 (mat cout_tile >= 4)")
mut("delay_cout_gated", [("assign delay_cout_cnt_bias_d[0] = cout_tile_cnt_q;", "assign delay_cout_cnt_bias_d[0] = tap_rd_en ? cout_tile_cnt_q : delay_cout_cnt_bias_q[0];")], "cong tap_rd_en cho delay_cout (spec: khong can)", equiv="redundant")
# --- cong ra
mut("port_ky_kx_swap", [("kx            = kx_cnt_q[2:0];\n    ky            = ky_cnt_q[2:0];", "kx            = ky_cnt_q[2:0];\n    ky            = kx_cnt_q[2:0];")], "doi cong ky <-> kx")
mut("port_ox_oy_swap", [("ox            = ox_cnt_q;\n    oy            = oy_cnt_q;", "ox            = oy_cnt_q;\n    oy            = ox_cnt_q;")], "doi cong ox <-> oy")
mut("port_cin_cout_swap", [("cin_tile_cnt  = cin_tile_cnt_q;\n    cout_tile_cnt = cout_tile_cnt_q;", "cin_tile_cnt  = cout_tile_cnt_q;\n    cout_tile_cnt = cin_tile_cnt_q;")], "doi cong cin <-> cout")
# --- reset
mut("rst_fsm_run", [("fsm_q           <= S_IDLE;\n    end else", "fsm_q           <= S_RUN;\n    end else")], "reset dua FSM ve S_RUN")
mut("rst_oy_none", [("        oy_cnt_q        <= '0;\n        kx_cnt_q        <= '0;\n        ky_cnt_q        <= '0;\n        drain_cnt_q     <= '0;\n        fsm_q           <= S_IDLE;", "        kx_cnt_q        <= '0;\n        ky_cnt_q        <= '0;\n        drain_cnt_q     <= '0;\n        fsm_q           <= S_IDLE;")], "reset khong xoa oy (S_IDLE xoa o cycle sau)")
mut("rst_drain_none", [("        drain_cnt_q     <= '0;\n        fsm_q           <= S_IDLE;", "        fsm_q           <= S_IDLE;")], "reset khong xoa drain_cnt (S_IDLE xoa)", equiv="redundant")
mut("rst_pipe_first_none", [("            first_pipe_q[k]            <= 1'b0;\n            last_pipe_q[k]             <= 1'b0;\n            delay_cout_cnt_bias_q[k]   <= '0;\n        end\n    end else", "            last_pipe_q[k]             <= 1'b0;\n            delay_cout_cnt_bias_q[k]   <= '0;\n        end\n    end else")], "reset khong xoa first_pipe")
mut("rst_pipe_last_none", [("            first_pipe_q[k]            <= 1'b0;\n            last_pipe_q[k]             <= 1'b0;\n            delay_cout_cnt_bias_q[k]   <= '0;\n        end\n    end else", "            first_pipe_q[k]            <= 1'b0;\n            delay_cout_cnt_bias_q[k]   <= '0;\n        end\n    end else")], "reset khong xoa last_pipe (bias_rd_en ma)")
mut("rst_sync_main", [("always_ff @(posedge clk or negedge rst_n) begin\n    if (!rst_n) begin\n        cin_tile_cnt_q", "always_ff @(posedge clk) begin\n    if (!rst_n) begin\n        cin_tile_cnt_q")], "reset dong bo cho FSM va bo dem")
mut("rst_sync_pipe", [("always_ff @(posedge clk or negedge rst_n) begin\n    if (!rst_n) begin\n        for", "always_ff @(posedge clk) begin\n    if (!rst_n) begin\n        for")], "reset dong bo cho thanh ghi tre")

NAMES = [m[0] for m in M]


def make(name):
    _, reps, note, equiv = next(m for m in M if m[0] == name)
    s = SRC
    for old, new in reps:
        assert s.count(old) == 1, f"{name}: '{old[:50]}' xuat hien {s.count(old)} lan"
        s = s.replace(old, new)
    d = f"{WORK}/{name}"
    os.makedirs(d, exist_ok=True)
    p = f"{d}/control_fsm.sv"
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
    rc, out = run(f"make RTL={path} SIM_BUILD={sb} SEED=1 FAST=1 N_RAND={os.environ.get('NR', '3000')} PORT_ONLY={1 if port_only else 0} 2>&1", cwd=TB)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", out)
    if not m:
        return "COMPILE_ERR" if re.search(r"error|Unable", out) else "NO_RESULT", out[-300:]
    if int(m.group(3)):
        return "KILLED", ",".join(re.findall(r"fsm\w+|zz_\w+", " ".join(re.findall(r"(\w+)\s+FAIL", out)))[:3])
    soft = re.search(r"SOFT_WARNINGS=(\d+)", out)
    soft = int(soft.group(1)) if soft else 0
    return ("SOFT", f"{soft} canh bao mem") if soft else ("SURVIVED", "")


def sva(path, name):
    d = f"{WORK}/{name}/vl"
    shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    rc, out = run(f"verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_fsm -Mdir {d} -o tb "
                  f"{path} {ROOT}/sva/fsm_sva.sv {TB}/sv/tb_fsm.sv", timeout=1200)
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
