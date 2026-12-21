"""Mutation testing cho conv_accel_top: moi mutant sua DUNG 1 cho trong day noi / tham so cua top. KILLED = bench fail. JOBS=2."""
import os, re, shutil, subprocess, sys, json
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(f"{ROOT}/rtl_top/conv_accel_top.sv").read()
M = []
def m(name, old, new, note=""):
    M.append((name, old, new, note))

m("busy_0", "assign busy  = fsm_busy;", "assign busy  = 1'b0;")
m("done_0", "assign done  = fsm_done;", "assign done  = 1'b0;")
m("error_0", "assign error = cfg_error;", "assign error = 1'b0;")
m("cfg_busy_in0", ".busy_in(fsm_busy)", ".busy_in(1'b0)")
m("cfg_done_in0", ".done_in(fsm_done)", ".done_in(1'b0)")
m("fsm_skipen_0", ".cfg_skip_en(cfg_skip_en),\n        .busy(fsm_busy)", ".cfg_skip_en(1'b0),\n        .busy(fsm_busy)")
m("fsm_cin_cout_swap", ".cfg_num_cin_tiles(cfg_num_cin_tiles),\n        .cfg_num_cout_tiles(cfg_num_cout_tiles),\n        .cfg_out_h", ".cfg_num_cin_tiles(cfg_num_cout_tiles),\n        .cfg_num_cout_tiles(cfg_num_cin_tiles),\n        .cfg_out_h")
m("fsm_outhw_swap", ".cfg_out_h(cfg_out_h), .cfg_out_w(cfg_out_w),\n        .cfg_skip_en", ".cfg_out_h(cfg_out_w), .cfg_out_w(cfg_out_h),\n        .cfg_skip_en")
m("fsm_ksize_0", ".cfg_kernel_size(cfg_kernel_size),\n        .cfg_num_cin_tiles(cfg_num_cin_tiles),\n        .cfg_num_cout_tiles", ".cfg_kernel_size(3'd3),\n        .cfg_num_cin_tiles(cfg_num_cin_tiles),\n        .cfg_num_cout_tiles")
m("fsm_wready_1", ".window_ready(window_ready),\n        .bias_rd_en", ".window_ready(1'b1),\n        .bias_rd_en")
m("fsm_af_0", ".ofifo_almost_full(ofifo_almost_full)\n    );\n\n    // #12", ".ofifo_almost_full(1'b0)\n    );\n\n    // #12")
m("fsm_wld_1", ".weight_load_done(weight_load_done),", ".weight_load_done(1'b0),")
m("fsm_bld_0", ".bias_load_done(bias_load_done),", ".bias_load_done(1'b0),")
m("fsm_sld_0", ".skip_load_done(skip_load_done),", ".skip_load_done(1'b0),")
m("fsm_fs_0", ".frame_start(frame_start),\n        .cfg_kernel_size(cfg_kernel_size),\n        .cfg_num_cin_tiles(cfg_num_cin_tiles),\n        .cfg_num_cout_tiles", ".frame_start(1'b0),\n        .cfg_kernel_size(cfg_kernel_size),\n        .cfg_num_cin_tiles(cfg_num_cin_tiles),\n        .cfg_num_cout_tiles")
m("w_fs_0", ".clk(clk), .rst_n(rst_n), .frame_start(frame_start),\n        .cfg_kernel_size(cfg_kernel_size), .cfg_num_cin_tiles(cfg_num_cin_tiles),", ".clk(clk), .rst_n(rst_n), .frame_start(1'b0),\n        .cfg_kernel_size(cfg_kernel_size), .cfg_num_cin_tiles(cfg_num_cin_tiles),")
m("w_ksize_swap", ".cfg_kernel_size(cfg_kernel_size), .cfg_num_cin_tiles(cfg_num_cin_tiles),\n        .valid_in(wload_valid)", ".cfg_kernel_size(cfg_stride + 3'd0), .cfg_num_cin_tiles(cfg_num_cin_tiles),\n        .valid_in(wload_valid)")
m("w_cin_tiles_cout", ".cfg_kernel_size(cfg_kernel_size), .cfg_num_cin_tiles(cfg_num_cin_tiles),\n        .valid_in(wload_valid)", ".cfg_kernel_size(cfg_kernel_size), .cfg_num_cin_tiles(cfg_num_cout_tiles),\n        .valid_in(wload_valid)")
m("w_data_swap_last", ".data_in(wload_data), .last_in(wload_last),", ".data_in(wload_data), .last_in(1'b0),")
m("w_rden_0", ".rd_en(tap_rd_en),\n        .cout_tile_cnt(cout_tile_cnt)", ".rd_en(1'b0),\n        .cout_tile_cnt(cout_tile_cnt)")
m("w_kykx_swap", ".cout_tile_cnt(cout_tile_cnt), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),", ".cout_tile_cnt(cout_tile_cnt), .ky(kx), .kx(ky), .cin_tile_cnt(cin_tile_cnt),")
m("w_cin_cout_swap", ".cout_tile_cnt(cout_tile_cnt), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),", ".cout_tile_cnt(cin_tile_cnt), .ky(ky), .kx(kx), .cin_tile_cnt(cout_tile_cnt),")
m("b_rden_tap", ".rd_en(bias_rd_en), .rd_base(bias_rd_base),", ".rd_en(tap_rd_en), .rd_base(bias_rd_base),")
m("b_base_0", ".rd_en(bias_rd_en), .rd_base(bias_rd_base),", ".rd_en(bias_rd_en), .rd_base({BADDR_W{1'b0}}),")
m("b_fs_0", ".clk(clk), .rst_n(rst_n), .frame_start(frame_start),\n        .valid_in(bload_valid)", ".clk(clk), .rst_n(rst_n), .frame_start(1'b0),\n        .valid_in(bload_valid)")
m("b_last_0", ".data_in(bload_data), .last_in(bload_last),", ".data_in(bload_data), .last_in(1'b0),")
m("s_gate_missing", ".rd_en(bias_rd_en & cfg_skip_en),", ".rd_en(bias_rd_en),", "Q-SKIP-03: cong AND #38")
m("s_gate_or", ".rd_en(bias_rd_en & cfg_skip_en),", ".rd_en(bias_rd_en | cfg_skip_en),")
m("s_rden_0", ".rd_en(bias_rd_en & cfg_skip_en),", ".rd_en(1'b0),")
m("s_fs_0", ".clk(clk), .rst_n(rst_n), .frame_start(frame_start),\n        .valid_in(skip_valid)", ".clk(clk), .rst_n(rst_n), .frame_start(1'b0),\n        .valid_in(skip_valid)")
m("s_last_0", ".data_in(skip_data), .last_in(skip_last),", ".data_in(skip_data), .last_in(1'b0),")
m("s_rdskip_0", ".skip_in(rd_skip)", ".skip_in('{default:8'sd0})")
m("l_fs_0", ".clk(clk), .rst_n(rst_n), .frame_start(frame_start),\n        .cfg_kernel_size(cfg_kernel_size),\n        .cfg_in_height", ".clk(clk), .rst_n(rst_n), .frame_start(1'b0),\n        .cfg_kernel_size(cfg_kernel_size),\n        .cfg_in_height")
m("l_hw_swap", ".cfg_in_height(cfg_in_height), .cfg_in_width(cfg_in_width),\n        .cfg_stride", ".cfg_in_height(cfg_in_width), .cfg_in_width(cfg_in_height),\n        .cfg_stride")
m("l_stride_1", ".cfg_stride(cfg_stride),\n        .cfg_pad_top", ".cfg_stride(2'd1),\n        .cfg_pad_top")
m("l_pad_swap", ".cfg_pad_top(cfg_pad_top), .cfg_pad_left(cfg_pad_left),\n        .valid_in(in_valid)", ".cfg_pad_top(cfg_pad_left), .cfg_pad_left(cfg_pad_top),\n        .valid_in(in_valid)")
m("l_pad_0", ".cfg_pad_top(cfg_pad_top), .cfg_pad_left(cfg_pad_left),\n        .valid_in(in_valid)", ".cfg_pad_top(3'd0), .cfg_pad_left(3'd0),\n        .valid_in(in_valid)")
m("l_ksize_0", ".cfg_kernel_size(cfg_kernel_size),\n        .cfg_in_height", ".cfg_kernel_size(3'd1),\n        .cfg_in_height")
m("l_oyox_swap", ".oy(oy), .ox(ox), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),\n        .buf_rd_valid", ".oy(ox), .ox(oy), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),\n        .buf_rd_valid")
m("l_kykx_swap", ".oy(oy), .ox(ox), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),\n        .buf_rd_valid", ".oy(oy), .ox(ox), .ky(kx), .kx(ky), .cin_tile_cnt(cin_tile_cnt),\n        .buf_rd_valid")
m("l_cin_0", ".oy(oy), .ox(ox), .ky(ky), .kx(kx), .cin_tile_cnt(cin_tile_cnt),\n        .buf_rd_valid", ".oy(oy), .ox(ox), .ky(ky), .kx(kx), .cin_tile_cnt(3'd0),\n        .buf_rd_valid")
m("l_rden_0", ".rd_en(tap_rd_en),\n        .oy(oy)", ".rd_en(1'b0),\n        .oy(oy)")
m("l_valid_0", ".valid_in(in_valid), .ready_in(in_ready), .data_in(in_data),", ".valid_in(1'b0), .ready_in(in_ready), .data_in(in_data),")
m("pea_valid_buf", "assign pea_valid_in = buf_rd_valid & w_rd_valid;", "assign pea_valid_in = buf_rd_valid;")
m("pea_valid_or", "assign pea_valid_in = buf_rd_valid & w_rd_valid;", "assign pea_valid_in = buf_rd_valid | w_rd_valid;")
m("pea_act_weight_swap_none", ".act_in(rd_data), .weight_in(rd_weight),", ".act_in(rd_data), .weight_in(rd_weight),", "equivalent (control)")
m("tree_valid_pea_in", ".pe_valid_in(pea_valid_out)", ".pe_valid_in(pea_valid_in)")
m("acc_first_last_swap", ".first_in(first_in_acc), .last_in(last_in_acc),", ".first_in(last_in_acc), .last_in(first_in_acc),")
m("acc_first_0", ".first_in(first_in_acc), .last_in(last_in_acc),", ".first_in(1'b0), .last_in(last_in_acc),")
m("acc_valid_tree_in", ".tree_valid_in(tree_out_valid)", ".tree_valid_in(pea_valid_out)")
m("post_valid_tree", ".acc_valid_in(acc_out_valid),", ".acc_valid_in(tree_out_valid),")
m("post_valid_bias", ".acc_valid_in(acc_out_valid),", ".acc_valid_in(b_rd_valid),")
m("post_skipen_1", ".skip_en(cfg_skip_en), .skip_shift(cfg_skip_shift),", ".skip_en(1'b1), .skip_shift(cfg_skip_shift),")
m("post_skipen_0", ".skip_en(cfg_skip_en), .skip_shift(cfg_skip_shift),", ".skip_en(1'b0), .skip_shift(cfg_skip_shift),")
m("post_skipshift_0", ".skip_en(cfg_skip_en), .skip_shift(cfg_skip_shift),", ".skip_en(cfg_skip_en), .skip_shift(5'd0),")
m("post_skipshift_rs", ".skip_en(cfg_skip_en), .skip_shift(cfg_skip_shift),", ".skip_en(cfg_skip_en), .skip_shift(cfg_requant_shift),")
m("post_relu_0", ".relu_bypass(cfg_relu_bypass),", ".relu_bypass(1'b0),")
m("post_relu_1", ".relu_bypass(cfg_relu_bypass),", ".relu_bypass(1'b1),")
m("post_rs_0", ".requant_shift(cfg_requant_shift),", ".requant_shift(5'd0),")
m("post_bias_0", ".bias_in(rd_bias)", ".bias_in('{default:32'sd0})")
m("ofifo_sr_0", ".soft_reset(soft_reset),\n        .ofifo_overflow", ".soft_reset(1'b0),\n        .ofifo_overflow")
m("ofifo_ready_1", ".valid_out(out_valid), .ready_out(out_ready)", ".valid_out(out_valid), .ready_out(1'b1)")
m("ofifo_valid_pre", ".valid_in(quant_valid_out), .data_in(quant_out),", ".valid_in(acc_out_valid), .data_in(quant_out),")
m("par_tree4", "parameter int PIPE_DELAY_TREE  = 5,", "parameter int PIPE_DELAY_TREE  = 4,")
m("par_tree6", "parameter int PIPE_DELAY_TREE  = 5,", "parameter int PIPE_DELAY_TREE  = 6,")
m("par_total8", "parameter int PIPE_DELAY_TOTAL = 9,", "parameter int PIPE_DELAY_TOTAL = 8,")
m("par_total10", "parameter int PIPE_DELAY_TOTAL = 9,", "parameter int PIPE_DELAY_TOTAL = 10,")
m("par_skipdepth1024", "parameter int SKIP_DEPTH       = 2048,", "parameter int SKIP_DEPTH       = 1024,")
m("par_maxcout32", "parameter int MAX_COUT         = 64,", "parameter int MAX_COUT         = 32,")
m("par_maxcin32", "parameter int MAX_CIN          = 64,", "parameter int MAX_CIN          = 32,")
m("par_kmax3", "parameter int K_MAX            = 5,", "parameter int K_MAX            = 3,")

def run(item):
    name, old, new, note = item
    if SRC.count(old) != 1:
        return name, "BAD_ANCHOR", SRC.count(old)
    d = f"{ROOT}/build/mutT/{name}"
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    open(f"{d}/conv_accel_top.sv", "w").write(SRC.replace(old, new))
    for f in ("test_top.py", "Makefile"):
        shutil.copy(f"{ROOT}/tb/top/{f}", d)
    env = dict(os.environ, ROOT=ROOT, FIX="1", SEED="1", TOP=f"{d}/conv_accel_top.sv", PATH="/opt/vlbin:" + os.environ["PATH"])
    p = subprocess.run(["make"], cwd=d, env=env, capture_output=True, text=True, timeout=1500)
    out = p.stdout + p.stderr
    mm = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", out)
    failed = re.findall(r"test_top\.(\w+)\s+FAIL", out)
    if mm and int(mm.group(3)) == 0:
        st = "SURVIVED"
    elif mm:
        st = "KILLED"
    else:
        st = "BUILD_ERR" if "rror" in out else "UNKNOWN"
    shutil.rmtree(f"{d}/sim_build_verilator_1_1", ignore_errors=True)
    return name, st, failed


if __name__ == "__main__":
    sel = sys.argv[1:] 
    items = [x for x in M if not sel or x[0] in sel]
    res = {}
    with ThreadPoolExecutor(int(os.environ.get("JOBS", "2"))) as ex:
        for name, st, info in ex.map(run, items):
            res[name] = (st, info)
            print(name, st, info, flush=True)
    json.dump(res, open(f"{ROOT}/build/mutT_res.json", "w"), indent=1)
    from collections import Counter
    print(Counter(v[0] for v in res.values()))
