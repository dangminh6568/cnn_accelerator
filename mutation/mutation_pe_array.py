"""Mutation test cho `pe_array` (vplan_pe_array.md muc 9).
Moi mutant khong tuong duong phai bi it nhat mot co che bat; mutant du kien tuong duong phai SONG SOT.
Loi bien dich/chay KHONG duoc tinh la 'bi bat' (se bao ERROR)."""
import os, re, subprocess, sys, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = open(f"{ROOT}/rtl/pe_array.sv").read()
MUT_DIR = f"{ROOT}/build/mutants_pea"
os.makedirs(MUT_DIR, exist_ok=True)

ACT = ".act_in   (act_in[i])"
WGT = ".weight_in (weight_in[i][j])"
RST = ".rst_n     (rst_n)"
VIN = ".valid_in  (valid_in)"
OUT = ".data_out  (product_out[i][j])"
VOUT = "assign valid_out = valid_out_mat[0][0];"

# name: (mo ta, [(old, new)], expect_equivalent)
MUTANTS = {
    "MA1": ("Dao broadcast: act_in[j] thay act_in[i]", [(ACT, ".act_in   (act_in[j])")], False),
    "MA2": ("Dao weight: weight_in[j][i]", [(WGT, ".weight_in (weight_in[j][i])")], False),
    "MA3": ("valid_out lay tu PE[7][7] thay PE[0][0]", [(VOUT, "assign valid_out = valid_out_mat[7][7];")], True),
    "MA4": ("PE[7][7] noi rst_n co dinh 1", [(RST, ".rst_n     ((i == 7 && j == 7) ? 1'b1 : rst_n)")], False),
    "MA5": ("PE[3][5] lay weight cua PE[3][4]",
            [(WGT, ".weight_in ((i == 3 && j == 5) ? weight_in[3][4] : weight_in[i][j])")], False),
    "MA6": ("Hang 7 lay act_in[6]", [(ACT, ".act_in   ((i == 7) ? act_in[6] : act_in[i])")], False),
    "MA7": ("PE[4][4] co valid_in co dinh 1", [(VIN, ".valid_in  ((i == 4 && j == 4) ? 1'b1 : valid_in)")], False),
    "MA8": ("Dao cot dau ra: product_out[i][COUT-1-j]", [(OUT, ".data_out  (product_out[i][COUT_TILE-1-j])")], False),
    "MA9": ("valid_out = valid_in (tre 0)", [(VOUT, "assign valid_out = valid_in;")], False),
    "MA10": ("PE[1][6] lay act_in[2] thay act_in[1]",
             [(ACT, ".act_in   ((i == 1 && j == 6) ? act_in[2] : act_in[i])")], False),
}


def make(name, edits):
    s = SRC
    for old, new in edits:
        assert s.count(old) == 1, f"{name}: khong tim thay dung mot lan: {old!r} (dem={s.count(old)})"
        s = s.replace(old, new)
    p = f"{MUT_DIR}/pe_array_{name}.sv"
    open(p, "w").write(s)
    return p


def run_cocotb(rtl, name):
    res = f"{MUT_DIR}/results_{name}.xml"
    if os.path.exists(res): os.remove(res)
    env = dict(os.environ, SEED="1", PEA_RTL=rtl, SIM_BUILD=f"{MUT_DIR}/sim_{name}", COCOTB_RESULTS_FILE=res,
               COV_OUT=f"{MUT_DIR}/cov_{name}.txt")
    r = subprocess.run(["make", "-C", f"{ROOT}/tb/pe_array"], env=env, capture_output=True, text=True, timeout=1800)
    if not os.path.exists(res):
        return None, [], (r.stdout + r.stderr)[-400:]
    fails = []
    for tc in ET.parse(res).getroot().iter("testcase"):
        if tc.find("failure") is not None or tc.find("error") is not None:
            fails.append(tc.get("name").replace("pea", "PEA-").split("_")[0] if False else tc.get("name"))
    return len(fails) > 0, fails, ""


def run_vl(rtl, name):
    b = f"{MUT_DIR}/vlpea_{name}"
    out = subprocess.run([f"{ROOT}/scripts/run_verilator_pea.sh", rtl, b],
                         capture_output=True, text=True, timeout=1800).stdout
    if "BUILD FAIL" in out:
        return None, [], 0, out[-400:]
    log = open(f"{b}/run.log", errors="ignore").read()
    sva = sorted(set(re.findall(r"SVA-A\d", log)))
    nerr = len(re.findall(r"^ERR", log, flags=re.M))
    dead = "RESULT: PASS" not in log
    return dead, sva, nerr, ""


def one(name):
    desc, edits, equiv = MUTANTS[name]
    p = make(name, edits)
    cdead, cfails, cerr = run_cocotb(p, name)
    vdead, sva, nerr, verr = run_vl(p, name)
    return name, desc, equiv, cdead, cfails, cerr, vdead, sva, nerr, verr


if __name__ == "__main__":
    only = sys.argv[1:] or list(MUTANTS)
    with ThreadPoolExecutor(max_workers=2) as ex:
        results = list(ex.map(one, only))
    bad = 0
    n_kill = n_noneq = 0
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
