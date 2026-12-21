"""Mutation test cho `accumulator_bank` (vplan_accumulator_bank.md muc 7).
Mutant khong tuong duong phai bi it nhat mot co che bat; mutant tuong duong phai SONG SOT.
Loi bien dich/chay KHONG duoc tinh la 'bi bat' (bao ERROR)."""
import os, re, subprocess, sys, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = open(f"{ROOT}/rtl_fix/accumulator_bank_fixed.sv").read()
MUT_DIR = f"{ROOT}/build/mutants_acc"
os.makedirs(MUT_DIR, exist_ok=True)

A_UPD = "acc_reg[j] <= (first_in ? ACC_ZERO : acc_reg[j]) + tree_in[j] ;"
A_OUT = "acc_out[j] <= first_in ? tree_in[j] : (acc_reg[j] + tree_in[j]);"

# name: (mo ta, [(old, new)], expect_equivalent)   -- mutate tren BAN DA SUA (rtl_fix), vi ban goc co bug (BUG-ACC-01)
MUTANTS = {
    "MC1": ("first_in khong xoa acc_reg", [(A_UPD, "acc_reg[j] <= acc_reg[j] + tree_in[j] ;")], False),
    "MC2": ("acc_out bo nhanh group 1 tap (REQ-ACC-03)", [(A_OUT, "acc_out[j] <= acc_reg[j] + tree_in[j];")], False),
    "MC3": ("acc_reg cap nhat khong can valid (REQ-ACC-04)", [("if(tree_valid_in)begin", "if(1'b1)begin")], False),
    "MC4": ("acc_out_valid khong can tree_valid_in", [("if (tree_valid_in && last_in) begin", "if (last_in) begin")], False),
    "MC5": ("acc_out thieu tap cuoi", [(A_OUT, "acc_out[j] <= first_in ? tree_in[j] : acc_reg[j];")], False),
    "MC6": ("acc_out_valid dinh o 1 (sticky)", [("acc_out_valid <= 1'b0;", ";")], False),
    "MC7": ("acc_reg hep 24 bit", [("logic signed [ACC_WIDTH-1:0] acc_reg", "logic signed [23:0] acc_reg")], False),
    "MC8": ("reset dong bo", [("always_ff @(posedge clk or negedge rst_n)", "always_ff @(posedge clk)")], False),
    "MC9": ("TAI TAO BUG-ACC-01 ('0 khong dau)", [("(first_in ? ACC_ZERO : acc_reg[j])", "(first_in ? '0 : acc_reg[j])")], False),
    "MC10": ("reset khong xoa acc_reg (spec im lang, Q-ACC-01)", [("acc_reg[j] <= '0 ;", ";")], False),
    "MC11": ("acc_out_valid = !first_in (mat valid group 1 tap)", [("acc_out_valid <= 1'b1;", "acc_out_valid <= !first_in;")], False),
    "MC12": ("reset khong xoa acc_out (du lieu, spec im lang)", [("acc_out[j] <= '0;", ";")], False),
    "MC13": ("doi thu tu toan hang cua phep cong (tuong duong)",
             [(A_UPD, "acc_reg[j] <= tree_in[j] + (first_in ? ACC_ZERO : acc_reg[j]) ;")], True),
}


def make(name, edits):
    s = SRC
    for old, new in edits:
        assert s.count(old) == 1, f"{name}: khong tim thay dung mot lan: {old!r} (dem={s.count(old)})"
        s = s.replace(old, new)
    p = f"{MUT_DIR}/accumulator_bank_{name}.sv"
    open(p, "w").write(s)
    return p


def run_cocotb(rtl, name):
    res = f"{MUT_DIR}/results_{name}.xml"
    if os.path.exists(res): os.remove(res)
    env = dict(os.environ, SEED="1", ACC_RTL=rtl, SIM_BUILD=f"{MUT_DIR}/sim_{name}", COCOTB_RESULTS_FILE=res,
               COV_OUT=f"{MUT_DIR}/cov_{name}.txt")
    r = subprocess.run(["make", "-C", f"{ROOT}/tb/accumulator_bank"], env=env, capture_output=True, text=True, timeout=1800)
    if not os.path.exists(res):
        return None, [], (r.stdout + r.stderr)[-400:]
    fails = [tc.get("name") for tc in ET.parse(res).getroot().iter("testcase")
             if tc.find("failure") is not None or tc.find("error") is not None]
    return len(fails) > 0, fails, ""


def run_vl(rtl, name):
    b = f"{MUT_DIR}/vlacc_{name}"
    out = subprocess.run([f"{ROOT}/scripts/run_verilator_acc.sh", rtl, b], capture_output=True, text=True, timeout=1800).stdout
    if "BUILD FAIL" in out:
        return None, [], 0, out[-400:]
    log = open(f"{b}/run.log", errors="ignore").read()
    sva = sorted(set(re.findall(r"SVA-C\d", log)))
    nerr = len(re.findall(r"^ERR", log, flags=re.M))
    return "RESULT: PASS" not in log, sva, nerr, ""


def one(name):
    desc, edits, equiv = MUTANTS[name]
    p = make(name, edits)
    cdead, cfails, cerr = run_cocotb(p, name)
    vdead, sva, nerr, verr = run_vl(p, name)
    return name, desc, equiv, cdead, cfails, cerr, vdead, sva, nerr, verr


if __name__ == "__main__":
    only = sys.argv[1:] or list(MUTANTS)
    with ThreadPoolExecutor(max_workers=3) as ex:
        results = list(ex.map(one, only))
    bad = n_kill = n_noneq = 0
    for name, desc, equiv, cdead, cfails, cerr, vdead, sva, nerr, verr in results:
        if cdead is None or vdead is None:
            verdict = "*** ERROR (khong chay duoc) ***"; bad += 1
        else:
            killed = cdead or vdead
            if equiv:
                verdict = "SONG SOT (du kien tuong duong)" if not killed else "*** BI BAT NGOAI DU KIEN ***"
                bad += killed
            else:
                verdict = "KILLED" if killed else "*** SURVIVED ***"
                bad += (not killed); n_noneq += 1; n_kill += killed
        print(f"{name} [{desc}] -> {verdict}")
        print(f"    cocotb fail: {cfails if cdead is not None else cerr}")
        print(f"    verilator SV bench: {'FAIL' if vdead else 'pass' if vdead is not None else verr}; ERR lines: {nerr}; SVA fired: {sva}")
    print(f"\nMUTATION SCORE (khong tuong duong): {n_kill}/{n_noneq}")
    sys.exit(0 if bad == 0 else 1)
