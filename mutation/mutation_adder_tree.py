"""Mutation test cho `adder_tree` (vplan_adder_tree.md muc 7).
Mutant khong tuong duong phai bi it nhat mot co che bat; mutant tuong duong phai SONG SOT.
Loi bien dich/chay KHONG duoc tinh la 'bi bat' (bao ERROR)."""
import os, re, subprocess, sys, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = open(f"{ROOT}/rtl/adder_tree.sv").read()
MUT_DIR = f"{ROOT}/build/mutants_tree"
os.makedirs(MUT_DIR, exist_ok=True)

S1_0 = "stg1_sum [0][j] <= pe_in [0][j] + pe_in [1][j];"
S1_1 = "stg1_sum [1][j] <= pe_in [2][j] + pe_in [3][j];"
S1_3 = "stg1_sum [3][j] <= pe_in [6][j] + pe_in [7][j];"
S2_1 = "stg2_sum [1][j] <= stg1_sum [2][j] + stg1_sum [3][j];"
OUT = "tree_out[j] <= stg2_sum [0][j] + stg2_sum [1][j];"

# name: (mo ta, [(old, new)], expect_equivalent)
MUTANTS = {
    "MT1": ("stg1[1] = pe_in[2] + pe_in[2] (trung hang)", [(S1_1, "stg1_sum [1][j] <= pe_in [2][j] + pe_in [2][j];")], False),
    "MT2": ("stg1[3] = pe_in[6] (bo hang 7)", [(S1_3, "stg1_sum [3][j] <= pe_in [6][j];")], False),
    "MT3": ("cot 3 cua stg1[0] lay pe_in[1][2] (lan cot)",
            [(S1_0, "stg1_sum [0][j] <= pe_in [0][j] + pe_in [1][(j==3)?2:j];")], False),
    "MT4": ("stg1_sum hep 16 bit", [("logic signed [RESULT_WIDTH:0]   stg1_sum", "logic signed [RESULT_WIDTH-1:0] stg1_sum")], False),
    "MT5": ("stg2_sum hep 17 bit", [("logic signed [RESULT_WIDTH+1:0] stg2_sum", "logic signed [RESULT_WIDTH:0]   stg2_sum")], False),
    "MT6": ("cong cuoi cat con 18 bit", [(OUT, "tree_out[j] <= $signed(18'(stg2_sum [0][j] + stg2_sum [1][j]));")], False),
    "MT7": ("valid_stg2 <= pe_valid_in (valid som)", [("valid_stg2 <= valid_stg1;", "valid_stg2 <= pe_valid_in;")], False),
    "MT8": ("tang 1 cap nhat khong dieu kien (mat giu du lieu)", [("if(pe_valid_in)begin", "if(1'b1)begin")], False),
    "MT9": ("reset dong bo", [("always_ff @(posedge clk or negedge rst_n)", "always_ff @(posedge clk)")], False),
    "MT10": ("reset khong xoa tree_out", [("            tree_out[j] <= '0;", "            ;")], False),
    "MT11": ("tang 3 cho phep boi valid_stg1", [("if(valid_stg2)begin", "if(valid_stg1)begin")], False),
    "MT12": ("stg2[1] = stg1[2] + stg1[2]", [(S2_1, "stg2_sum [1][j] <= stg1_sum [2][j] + stg1_sum [2][j];")], False),
    "MT13": ("tang 2 cho phep boi valid_stg2", [("if(valid_stg1)begin", "if(valid_stg2)begin")], False),
    "MT14": ("hoan vi hang trong cap (giao hoan)",
             [(S1_0, "stg1_sum [0][j] <= pe_in [2][j] + pe_in [1][j];"),
              (S1_1, "stg1_sum [1][j] <= pe_in [0][j] + pe_in [3][j];")], True),
}


def make(name, edits):
    s = SRC
    for old, new in edits:
        assert s.count(old) == 1, f"{name}: khong tim thay dung mot lan: {old!r} (dem={s.count(old)})"
        s = s.replace(old, new)
    p = f"{MUT_DIR}/adder_tree_{name}.sv"
    open(p, "w").write(s)
    return p


def run_cocotb(rtl, name):
    res = f"{MUT_DIR}/results_{name}.xml"
    if os.path.exists(res): os.remove(res)
    env = dict(os.environ, SEED="1", TREE_RTL=rtl, SIM_BUILD=f"{MUT_DIR}/sim_{name}", COCOTB_RESULTS_FILE=res,
               COV_OUT=f"{MUT_DIR}/cov_{name}.txt")
    r = subprocess.run(["make", "-C", f"{ROOT}/tb/adder_tree"], env=env, capture_output=True, text=True, timeout=1800)
    if not os.path.exists(res):
        return None, [], (r.stdout + r.stderr)[-400:]
    fails = [tc.get("name") for tc in ET.parse(res).getroot().iter("testcase")
             if tc.find("failure") is not None or tc.find("error") is not None]
    return len(fails) > 0, fails, ""


def run_vl(rtl, name):
    b = f"{MUT_DIR}/vltree_{name}"
    out = subprocess.run([f"{ROOT}/scripts/run_verilator_tree.sh", rtl, b], capture_output=True, text=True, timeout=1800).stdout
    if "BUILD FAIL" in out:
        return None, [], 0, out[-400:]
    log = open(f"{b}/run.log", errors="ignore").read()
    sva = sorted(set(re.findall(r"SVA-T\d", log)))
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
