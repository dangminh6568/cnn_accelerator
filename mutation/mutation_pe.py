"""Mutation test cho `pe` (vplan_pe.md muc 9). Moi mutant phai bi it nhat mot co che bat."""
import os, re, subprocess, sys, xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = open(f"{ROOT}/rtl/pe.sv").read()
MUT_DIR = f"{ROOT}/build/mutants"
os.makedirs(MUT_DIR, exist_ok=True)

SIGN_ACT = "input  logic signed [DATA_WIDTH-1:0]    act_in,"
MUTANTS = {
    "M1": ("Bo signed o act_in (nhan khong dau)",
           [(SIGN_ACT, "input  logic        [DATA_WIDTH-1:0]    act_in,")]),
    "M2": ("Bo dieu kien if(valid_in) quanh result",
           [("            if (valid_in) begin\n                result <= weight_in * act_in;\n            end ",
             "            result <= weight_in * act_in;")]),
    "M3": ("Tre valid_out them 1 cycle",
           [("    logic signed [RESULT_WIDTH-1:0] result;",
             "    logic signed [RESULT_WIDTH-1:0] result;\n    logic v1;"),
            ("            valid_out <= valid_in;", "            v1 <= valid_in; valid_out <= v1;"),
            ("            valid_out <= 1'b0;", "            valid_out <= 1'b0; v1 <= 1'b0;")]),
    "M4": ("valid_out to hop tu valid_in (tre 0)",
           [("            valid_out <= valid_in;", ""),
            ("            valid_out <= 1'b0;", ""),
            ("    assign data_out = result;", "    assign data_out = result;\n    assign valid_out = valid_in;")]),
    "M5": ("Reset khong xoa result",
           [("            result    <= '0;\n", "")]),
    "M6": ("Reset dong bo thay vi bat dong bo",
           [("always_ff @(posedge clk or negedge rst_n)", "always_ff @(posedge clk)")]),
    "M7": ("Ket qua chi 15 bit (cat bit)",
           [("result <= weight_in * act_in;", "result <= 16'(signed'(15'(weight_in * act_in)));")]),
    "M8": ("Dao dau khi ca hai toan hang am",
           [("result <= weight_in * act_in;",
             "result <= (weight_in < 0 && act_in < 0) ? -(weight_in * act_in) : (weight_in * act_in);")]),
}


def make(name, edits):
    s = SRC
    for old, new in edits:
        assert s.count(old) == 1, f"{name}: khong tim thay mot lan: {old!r}"
        s = s.replace(old, new)
    p = f"{MUT_DIR}/pe_{name}.sv"
    open(p, "w").write(s)
    return p


def run_cocotb(rtl, name):
    res = f"{MUT_DIR}/results_{name}.xml"
    if os.path.exists(res): os.remove(res)
    env = dict(os.environ, SEED="1", RTL=rtl, SIM_BUILD=f"{MUT_DIR}/sim_{name}", COCOTB_RESULTS_FILE=res,
               COV_OUT=f"{MUT_DIR}/cov_{name}.txt")
    subprocess.run(["make", "-C", f"{ROOT}/tb/pe"], env=env, capture_output=True, text=True, timeout=900)
    if not os.path.exists(res): return None, ["(khong co ket qua - loi bien dich?)"]
    fails = []
    for tc in ET.parse(res).getroot().iter("testcase"):
        if tc.find("failure") is not None or tc.find("error") is not None:
            fails.append(tc.get("name"))
    return len(fails) > 0, fails


def run_vl(rtl, name):
    out = subprocess.run([f"{ROOT}/scripts/run_verilator.sh", rtl, f"{MUT_DIR}/vl_{name}"],
                         capture_output=True, text=True, timeout=900).stdout
    sva = sorted(set(re.findall(r"SVA-\d+", out)))
    dead = "RESULT: PASS" not in out
    return dead, sva, out


if __name__ == "__main__":
    only = sys.argv[1:] or list(MUTANTS)
    summary = []
    for name in only:
        desc, edits = MUTANTS[name]
        p = make(name, edits)
        cdead, cfails = run_cocotb(p, name)
        vdead, sva, vout = run_vl(p, name)
        killed = bool(cdead) or vdead
        summary.append((name, desc, killed, cfails, vdead, sva))
        print(f"{name} [{desc}] -> {'KILLED' if killed else '*** SURVIVED ***'}")
        print(f"    cocotb fail: {cfails}")
        print(f"    verilator SV bench: {'FAIL' if vdead else 'pass'}; SVA fired: {sva}")
    n = sum(1 for s in summary if s[2])
    print(f"\nMUTATION SCORE: {n}/{len(summary)}")
    sys.exit(0 if n == len(summary) else 1)
