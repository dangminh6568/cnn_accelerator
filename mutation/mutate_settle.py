"""Mutation cho phan sua OI-02 trong control_fsm (oy_prev_q / oy_settling). 3 che do: cocotb module (Icarus), Verilator+SVA (+fixed), he thong (top10 K=1)."""
import os, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(f"{R}/rtl_fix/control_fsm_fixed.sv").read()
A = "assign oy_settling = (oy_cnt_q != oy_prev_q);"
B = "else        oy_prev_q <= oy_cnt_q;"
S = "|| (!window_ready) || oy_settling;"
M = [
 ("no_settle", S, "|| (!window_ready);", "bo han chan = ban goc"),
 ("ne_to_eq", A, "assign oy_settling = (oy_cnt_q == oy_prev_q);", ""),
 ("prev_never", B, "else        oy_prev_q <= oy_prev_q;", "oy_prev khong cap nhat"),
 ("prev_ox", B, "else        oy_prev_q <= ox_cnt_q;", ""),
 ("gt_instead", A, "assign oy_settling = (oy_cnt_q > oy_prev_q);", "oy chi tang trong RUN: tuong duong?"),
 ("low_bit_only", A, "assign oy_settling = (oy_cnt_q[0] != oy_prev_q[0]);", "oy +1 moi lan: tuong duong?"),
 ("only_boundary", S, "|| (!window_ready) || (oy_settling && at_group_boundary);", "tap dau luon o ranh gioi: tuong duong?"),
 ("settle_2cyc", A, "logic [DIM_W-1:0] oy_prev2_q; always_ff @(posedge clk or negedge rst_n) if (!rst_n) oy_prev2_q <= '0; else oy_prev2_q <= oy_prev_q;\nassign oy_settling = (oy_cnt_q != oy_prev_q) || (oy_prev_q != oy_prev2_q);", "dung 2 cycle: dung du lieu, sai chi phi"),
 ("rst_prev_ones", "if (!rst_n) oy_prev_q <= '0;", "if (!rst_n) oy_prev_q <= '1;", "reset gia tri khac"),
 ("settle_only_k1", S, "|| (!window_ready) || (oy_settling && cfg_kernel_size == 3'd1);", "chi K=1: dung du lieu, sai chi phi"),
 ("settle_stall_af_too", S, "|| (!window_ready) || oy_settling || (oy_settling && ofifo_almost_full);", "thua: tuong duong"),
]

def run(it):
    n, old, new, note = it
    assert SRC.count(old) == 1, n
    d = f"{R}/build/mutS/{n}"; shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    f = f"{d}/fsm.sv"; open(f, "w").write(SRC.replace(old, new))
    res = {}
    # 1. cocotb module (Icarus)
    e = dict(os.environ, FSM_FIX="1", SIM_BUILD=f"{d}/sb", RTL=f, SEED="1", N_RAND="8000")
    p = subprocess.run(["make"], cwd=f"{R}/tb/control_fsm", env=e, capture_output=True, text=True)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", p.stdout)
    res["cocotb"] = "BUILD_ERR" if not m else ("SURV" if int(m.group(3)) == 0 else "KILL")
    shutil.rmtree(f"{R}/tb/control_fsm/results.xml", ignore_errors=True)
    # 2. Verilator + SVA
    b = f"{d}/vl"; 
    q = subprocess.run(f"/usr/bin/verilator --binary --assert --timing -Wno-fatal -Wno-lint -Wno-style -O0 -CFLAGS -O0 --top-module tb_fsm -Mdir {b} -o tb {f} {R}/sva/fsm_sva.sv {R}/tb/control_fsm/sv/tb_fsm.sv", shell=True, capture_output=True, text=True)
    bad = 0
    for s in (1, 2, 3, 4):
        o = subprocess.run([f"{b}/tb", f"+seed={s}", "+ncyc=60000", "+fixed"], capture_output=True, text=True)
        if "TB_DONE" not in o.stdout + o.stderr:
            bad += 1
    res["sva"] = "KILL" if bad else "SURV"
    # 3. he thong
    e2 = dict(os.environ, FIX="1", SEED="1", FSMOVR=f, SIM_BUILD=f"{d}/sbt", COCOTB_TEST_FILTER="top10|top11", PATH="/opt/vlbin:" + os.environ["PATH"])
    p = subprocess.run(["make"], cwd=f"{d}", env=dict(e2), capture_output=True, text=True) if False else None
    shutil.copy(f"{R}/tb/top/test_top.py", d); shutil.copy(f"{R}/tb/top/Makefile", d)
    e2["ROOT"] = R
    p = subprocess.run(["make"], cwd=d, env=e2, capture_output=True, text=True)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", p.stdout)
    res["system"] = "BUILD_ERR" if not m else ("SURV" if int(m.group(3)) == 0 else "KILL")
    return n, res, note

if __name__ == "__main__":
    with ThreadPoolExecutor(2) as ex:
        for n, r, note in ex.map(run, M):
            print(n, r, note, flush=True)
