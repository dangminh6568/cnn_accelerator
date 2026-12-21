"""Bench he thong conv_accel_top (CONVX v4.0): 12 module RTL that + golden model Python doc lap (model/top_model.py).
Quy uoc thoi gian: input lai o suon XUONG, DUT lay mau o suon len (+5 ns); output lay mau 1 ns sau suon xuong (truoc suon len).
Bien moi truong: SEED, N_LAYERS (sweep), FIX=1 (control_fsm da sua OI-02), FAST=1 (ResNet-8 chi chay run 4, 7 + 1 run nho), RESNET=1 (chay du 9 run).
"""
import os
import random
import zlib
import cocotb
import numpy as np
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

from top_model import Layer, rand_layer, words_to_tensor, tensor_words, ceil_div, CT

SEED = int(os.environ.get("SEED", "1"))
FIX = os.environ.get("FIX", "0") == "1"
N_LAYERS = int(os.environ.get("N_LAYERS", "40"))
RESNET = os.environ.get("RESNET", "0") == "1"

# --------------------------------------------------------------------- coverage
COV = {}


class Cov:
    def __init__(self):
        self.bins = {}
        self.hit = set()

    def add(self, grp, *names):
        for n in names:
            self.bins[(grp, n)] = False

    def h(self, grp, name):
        if (grp, name) in self.bins:
            self.bins[(grp, name)] = True
        else:
            self.bins[(grp, name)] = True        # bin khong khai bao: ghi nhan nhung khong bat buoc


C = Cov()
for K in (1, 3, 5):
    for st in (1, 2):
        for pd in ("V", "S"):
            C.add("C1_cfg", f"K{K}s{st}{pd}")
C.add("C2_ncin", *range(1, 9))
C.add("C3_ncout", *range(1, 9))
C.add("C4_post", "skip0_relu", "skip0_byp", "skip1_relu", "skip1_byp")
C.add("C5_skshift", "0", "1-22", "23")
C.add("C6_rshift", "0", "1-30", "31")
C.add("C7_lane", "cin_full", "cin_partial", "cout_full", "cout_partial")
C.add("C8_backpressure", "almost_full_seen", "fifo_full16", "k1_single_tap_blocked", "release_burst")
C.add("C9_seq", "skip_big", "skip1_to_0", "skip0_to_1", "softreset_with_data", "softreset_ignored_busy", "junk_skip_when_off", "reset_mid_run")
C.add("C10_err", "ksize", "stride", "cin0", "cin65", "cout0", "cout65", "h0", "h257", "w0", "w257", "skipshift24", "err_start_ignored")
C.add("C11_nlbuf04", "pix_at_start_layer", "pix_at_start_after_layer")
C.add("C12_thr", "pix_slow", "w_slow", "b_slow", "s_slow", "out_rand")
C.add("C13_resnet", *[f"run{i}" for i in range(1, 10)])
C.add("C14_extreme", "act_min", "w_min", "bias_big", "skip_extreme_shift23", "sat_hi", "sat_lo")


def bind(n):
    return "0" if n == 0 else "1-22" if n < 23 else "23"


# --------------------------------------------------------------------- helpers
def iv(sig):
    v = sig.value
    if not v.is_resolvable:
        return -1
    return int(v)


class Stream:
    """Luong valid/data/last; mac dinh valid voi xac suat p moi cycle (khong giu valid: khac kieu AXI de khoet DUT)."""

    def __init__(self, words, p=1.0, junk_bits=0):
        self.words = list(words)
        self.i = 0
        self.p = p
        self.on = False
        self.junk_bits = junk_bits

    @property
    def finished(self):
        return self.i >= len(self.words)

    def drive(self, rng):
        if self.on and not self.finished and (self.p >= 1.0 or rng.random() < self.p):
            return 1, self.words[self.i], int(self.i == len(self.words) - 1)
        junk = rng.getrandbits(self.junk_bits) if self.junk_bits else 0
        return 0, junk, rng.getrandbits(1)

    def commit(self, acc):
        if acc:
            self.i += 1


class OutPat:
    """Mau out_ready."""

    def __init__(self, kind="always", p=1.0, hold=0):
        self.kind, self.p, self.hold = kind, p, hold
        self.full_cnt = 0
        self.rel = 0

    def val(self, sysm):
        if self.kind == "always":
            return 1
        if self.kind == "prob":
            return int(sysm.rng.random() < self.p)
        if self.kind == "never":
            return 0
        if self.kind in ("full_then_burst", "never") and sysm.layer_done():
            return 1 if self.kind == "full_then_burst" else 0
        if self.kind == "full_then_burst":          # giu 0 den khi almost_full dung >= hold cycle, roi tha tung dot
            if self.rel > 0:
                self.rel -= 1
                return 1
            if sysm.af_now:
                self.full_cnt += 1
            if self.full_cnt >= self.hold:
                self.full_cnt = 0
                self.rel = sysm.rng.randint(1, 30)
                COV_h("C8_backpressure", "release_burst")
                return 1
            return 0
        raise ValueError(self.kind)


def COV_h(g, n):
    C.h(g, n)


class Res:
    pass


# --------------------------------------------------------------------- he thong
class Sys:
    def __init__(self, dut, rng):
        self.dut = dut
        self.rng = rng
        self.cyc = 0
        self.out_words = []
        self.done_pulses = 0
        self.taps = 0
        self.max_cnt = 0
        self.af_now = 0
        self.w = self.b = self.k = self.p = None
        self.outp = OutPat()
        self.in_acc = 0
        self.progress = 0
        self.in_reset = True
        self.skip_en_exp = 0
        self.extra = []
        self.d0 = 0

    # ---- khoi tao ----
    @staticmethod
    async def create(dut, rng):
        s = Sys(dut, rng)
        cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
        s.idle_inputs()
        dut.rst_n.value = 0
        for _ in range(3):
            await FallingEdge(dut.clk)
        await FallingEdge(dut.clk)
        dut.rst_n.value = 1
        s.in_reset = False
        await s.step()
        return s

    def idle_inputs(self):
        d = self.dut
        d.cfg_addr.value = 0
        d.cfg_wdata.value = 0
        d.cfg_wen.value = 0
        d.cfg_ren.value = 0
        d.wload_valid.value = 0
        d.wload_data.value = 0
        d.wload_last.value = 0
        d.bload_valid.value = 0
        d.bload_data.value = 0
        d.bload_last.value = 0
        d.skip_valid.value = 0
        d.skip_data.value = 0
        d.skip_last.value = 0
        d.in_valid.value = 0
        d.in_data.value = 0
        d.out_ready.value = 0

    def layer_done(self):
        return self.done_pulses > self.d0

    def fail(self, msg):
        raise AssertionError(f"[cycle {self.cyc}] {msg}")

    # ---- mot cycle ----
    async def step(self, apb=None, pix_force=False):
        """apb: ('w', addr, data) | ('r', addr).  Tra ve rdata (khi doc)."""
        d = self.dut
        rng = self.rng
        await FallingEdge(d.clk)
        d.cfg_wen.value = 0
        d.cfg_ren.value = 0
        d.cfg_addr.value = rng.getrandbits(8) if apb is None else apb[1]
        d.cfg_wdata.value = rng.getrandbits(32)
        if apb is not None:
            if apb[0] == "w":
                d.cfg_wen.value = 1
                d.cfg_wdata.value = apb[2]
            else:
                d.cfg_ren.value = 1
        # luong
        drv = {}
        for nm, st, v, dat, last, wid in (("w", self.w, d.wload_valid, d.wload_data, d.wload_last, 512),
                                          ("b", self.b, d.bload_valid, d.bload_data, d.bload_last, 32),
                                          ("k", self.k, d.skip_valid, d.skip_data, d.skip_last, 64),
                                          ("p", self.p, d.in_valid, d.in_data, None, 512)):
            if st is None:
                val, data, last_v = 0, rng.getrandbits(wid), rng.getrandbits(1)
            else:
                val, data, last_v = st.drive(rng)
            if nm == "p" and pix_force and st is not None and not st.finished:
                val, data, last_v = 1, st.words[st.i], 0
            if nm == "b":
                data &= 0xFFFFFFFF
            v.value = val
            dat.value = data
            if last is not None:
                last.value = last_v
            drv[nm] = val
        orv = self.outp.val(self)
        d.out_ready.value = orv
        await Timer(1, "ns")
        # ---- lay mau truoc suon len ----
        if self.in_reset:
            await RisingEdge(d.clk)
            self.cyc += 1
            return 0
        rdata = iv(d.cfg_rdata)
        acc = {"w": drv["w"] and iv(d.wload_ready) == 1, "b": drv["b"] and iv(d.bload_ready) == 1,
               "k": drv["k"] and iv(d.skip_ready) == 1, "p": drv["p"] and iv(d.in_ready) == 1}
        self.in_ready_now = iv(d.in_ready)
        ov = iv(d.out_valid)
        if ov == -1:
            self.fail("out_valid = X")
        self.af_now = iv(d.ofifo_almost_full)
        if self.af_now == 1:
            COV_h("C8_backpressure", "almost_full_seen")
        cnt = iv(d.u_ofifo.count)
        if cnt > self.max_cnt:
            self.max_cnt = cnt
        if cnt == 16:
            COV_h("C8_backpressure", "fifo_full16")
        # invariants he thong
        self.check_inv(drv)
        if os.environ.get('DBG') and self.cyc < int(os.environ.get('DBG')):
            d_ = self.dut
            print('DBG', self.cyc, 'tap', d_.tap_rd_en.value, 'oy', d_.oy.value.to_unsigned() if d_.oy.value.is_resolvable else 'x', 'ox', d_.ox.value, 'ky', d_.ky.value, 'kx', d_.kx.value, 'wr', d_.window_ready.value, 'wrow', d_.u_lbuf.written_row.value, 'mrn', d_.u_lbuf.max_row_needed.value, 'inrdy', d_.in_ready.value, 'pv', d_.in_valid.value, 'bv', d_.buf_rd_valid.value, 'rd0', d_.rd_data[0].value, 'lb0', d_.u_lbuf.rd_data[0].value, 'pea_act0', d_.u_pea.act_in[0].value, 'rdw', d_.rd_weight.value if False else '', 'st', d_.u_fsm.fsm_q.value, 'fs', d_.frame_start.value)
        tap = iv(d.tap_rd_en)
        if tap == 1:
            self.taps += 1
        if ov == 1 and orv:
            data = d.out_data.value
            if not data.is_resolvable:
                d_ = self.dut
                info = {n: str(getattr(d_, n).value) for n in ("quant_valid_out", "acc_out_valid", "tree_out_valid", "pea_valid_out", "w_rd_valid", "buf_rd_valid", "b_rd_valid", "s_rd_valid", "cfg_skip_en", "cfg_relu_bypass", "cfg_requant_shift")}
                info["quant0"] = str(d_.quant_out[0].value)
                info["acc0"] = str(d_.acc_out[0].value)
                info["bias0"] = str(d_.rd_bias[0].value)
                info["skip0"] = str(d_.rd_skip[0].value)
                info["tree0"] = str(d_.tree_out[0].value)
                info["rd_data"] = [str(d_.rd_data[i].value) for i in range(3)]
                self.fail(f"out_data co X khi out_valid; {info}")
            self.out_words.append(int(data))
        dn = iv(d.done)
        if dn == 1:
            self.done_pulses += 1
        if any(acc.values()) or tap == 1 or (ov == 1 and orv) or dn == 1 or apb is not None:
            self.progress = 0
        else:
            self.progress += 1
        await RisingEdge(d.clk)
        self.cyc += 1
        for nm, st in (("w", self.w), ("b", self.b), ("k", self.k), ("p", self.p)):
            if st is not None:
                st.commit(acc[nm])
        self.in_acc = acc["p"]
        return rdata

    def check_inv(self, drv):
        d = self.dut
        # #30, #39, #38: rd_valid cua bias_mem / skip_mem bam theo acc_out_valid; skip_en = 0 => skip_mem khong duoc doc
        a, b, s = iv(d.acc_out_valid), iv(d.b_rd_valid), iv(d.s_rd_valid)
        if b != a:
            self.fail(f"bias_mem.rd_valid ({b}) != acc_out_valid ({a})")
        se = iv(d.cfg_skip_en)
        if se == 1 and s != a:
            self.fail(f"skip_mem.rd_valid ({s}) != acc_out_valid ({a}) khi skip_en = 1")
        if se == 0 and s != 0:
            self.fail("skip_mem bi doc khi skip_en = 0 (#38)")
        if iv(d.ofifo_overflow) != 0:
            self.fail("ofifo_overflow != 0 (REQ-SYS-09, OI-07)")
        if iv(d.buf_rd_valid) != iv(d.w_rd_valid):
            self.fail("buf_rd_valid != w_rd_valid (hai nhanh doc tap lech nhau)")
        for nm in ("wload_ready", "bload_ready", "skip_ready"):
            if iv(getattr(d, nm)) != 1:
                self.fail(f"{nm} != 1")
        if iv(d.tap_rd_en) == 1 and iv(d.busy) != 1:
            self.fail("tap_rd_en khi busy = 0")
        # stall giua group khong duoc xay ra: kiem o dut.u_fsm trong bench FSM; o day chi kiem busy/done
        if iv(d.done) == 1 and iv(d.busy) != 0:
            self.fail("done = 1 nhung busy = 1 (REQ-FSM-07)")

    async def idle(self, n):
        for _ in range(n):
            await self.step()

    # ---- APB ----
    async def wr(self, addr, data):
        await self.step(("w", addr, data))

    async def rd(self, addr):
        r = await self.step(("r", addr))
        return r

    async def configure(self, L):
        await self.wr(0x08, L.K | (L.stride << 3) | (L.same << 5))
        await self.wr(0x0C, L.cin | (L.cout << 8))
        await self.wr(0x10, L.H | (L.W << 10))
        await self.wr(0x14, L.rshift)
        await self.wr(0x18, L.relu_bypass | (L.skip_en << 1) | (L.skip_shift << 2))
        st = await self.rd(0x04)
        if st & 4:
            self.fail(f"STATUS.ERROR = 1 voi cau hinh hop le (STATUS = {st:#x})")

    # ---- mot layer ----
    async def run_layer(self, L, wp=1.0, bp=1.0, sp=1.0, pp=1.0, outp=None, pix_at_start=False, junk_skip=False,
                        gap=0, settle=3, expect=True, limit_idle=6000, drain_out=True, skip_override=None, hook=None, abort_after=None, soft=False):
        await self.idle(gap)
        await self.configure(L)
        self.w = Stream(L.weight_words(), wp, 512)
        self.b = Stream([x & 0xFFFFFFFF for x in L.bias_words()], bp, 32)
        sw = L.skip_words() if L.skip_en else ([self.rng.getrandbits(64) for _ in range(L.n_out_words())] if junk_skip else [])
        if skip_override is not None:
            sw = skip_override
        self.k = Stream(sw, sp, 64) if (L.skip_en or junk_skip or skip_override is not None) else None
        self.p = Stream(L.pixel_words(), pp, 512)
        self.outp = outp or OutPat()
        self.out_words = []
        d0, t0 = self.done_pulses, self.taps
        self.d0 = d0
        n_exp = L.n_out_words()
        # cycle START
        if pix_at_start:
            self.p.on = True
        await self.step(("w", 0x00, 1), pix_force=pix_at_start)
        self.start_in_ready = self.in_ready_now
        self.start_acc = self.in_acc
        self.w.on = True
        self.p.on = True
        if self.k is not None and not L.skip_en:
            self.k.on = True           # nap skip trong khi skip_en = 0 (REQ-SYS-14)
        self.progress = 0
        started = self.cyc
        # nap tuan tu weight -> bias -> skip; pixel doc lap
        while True:
            if self.w.finished and not self.b.on:
                self.b.on = True
            if self.b.finished and self.b.on and self.k is not None and L.skip_en and not self.k.on:
                self.k.on = True
            n_loop = self.cyc - started
            if abort_after is not None and n_loop >= abort_after:
                return None
            await self.step(apb=hook(self, n_loop) if hook else None)
            if self.done_pulses > d0 and len(self.out_words) >= n_exp:
                break
            if self.done_pulses > d0 and not drain_out:
                break
            if self.progress > limit_idle:
                self.fail(f"treo: {self.progress} cycle khong co tien trinh (taps={self.taps - t0}, out={len(self.out_words)}/{n_exp}, "
                          f"w={self.w.i}/{len(self.w.words)} b={self.b.i}/{len(self.b.words)} p={self.p.i}/{len(self.p.words)})")
            if self.cyc - started > 400 * (L.n_taps() + 200):
                self.fail("vuot tran toan cuc")
        await self.idle(settle)
        r = Res()
        r.taps = self.taps - t0
        r.cycles = self.cyc - started
        r.words = list(self.out_words)
        r.n_exp = n_exp
        r.done_pulses = self.done_pulses - d0
        r.pix_acc = self.p.i
        r.mismatch = []
        if expect:
            self.compare(L, r, soft=soft)
        return r

    def compare(self, L, r, soft=False):
        exp = L.out_words()
        if r.done_pulses != 1:
            self.fail(f"done phat {r.done_pulses} lan")
        if len(r.words) != len(exp):
            self.fail(f"so word output {len(r.words)} != {len(exp)}")
        if r.taps != L.n_taps():
            self.fail(f"so tap {r.taps} != {L.n_taps()} (REQ-FSM-02)")
        rows = min(L.H, (L.oh - 1) * L.stride + L.K - L.pt)       # cac hang sau hang cuoi can thiet khong bao gio duoc nhan (ready_in = !window_ready)
        # Sau tap cuoi, oy_cnt = out_h (qua cuoi) nen line_buffer co the nhan them hang (toi H*W) trong luc DRAIN: hop le, vo hai.
        if not (rows * L.W <= r.pix_acc <= L.H * L.W):
            self.fail(f"nhan {r.pix_acc} pixel, ngoai [{rows} hang x {L.W} = {rows * L.W}, H*W = {L.H * L.W}]")
        for i, (g, e) in enumerate(zip(r.words, exp)):
            if g != e:
                nct = L.ncout
                oy, rem = divmod(i, L.ow * nct)
                ox, ct = divmod(rem, nct)
                r.mismatch.append((i, oy, ox, ct))
        if r.mismatch and not soft:
            i, oy, ox, ct = r.mismatch[0]
            self.fail(f"output sai o word {i} (oy={oy} ox={ox} cout_tile={ct}): RTL {r.words[i]:016x} != golden {exp[i]:016x}; "
                      f"{len(r.mismatch)}/{len(exp)} word sai; K={L.K} s={L.stride} same={L.same} {L.cin}->{L.cout} {L.H}x{L.W}")
        self.cover(L)

    def cover(self, L):
        C.h("C1_cfg", f"K{L.K}s{L.stride}{'S' if L.same else 'V'}")
        C.h("C2_ncin", L.ncin)
        C.h("C3_ncout", L.ncout)
        C.h("C4_post", f"skip{L.skip_en}_{'byp' if L.relu_bypass else 'relu'}")
        if L.skip_en:
            C.h("C5_skshift", bind(L.skip_shift))
        C.h("C6_rshift", "0" if L.rshift == 0 else "31" if L.rshift == 31 else "1-30")
        C.h("C7_lane", "cin_full" if L.cin % CT == 0 else "cin_partial")
        C.h("C7_lane", "cout_full" if L.cout % CT == 0 else "cout_partial")


# --------------------------------------------------------------------- tao layer ngau nhien
def rand_cfg(rng, k1=None, **kw):
    """rng: numpy Generator. Tra ve tham so (K, stride, same, cin, cout, H, W)."""
    while True:
        K = int(rng.choice([1, 3, 5]))
        st = int(rng.choice([1, 2]))
        same = int(rng.integers(0, 2))
        cin = int(rng.integers(1, 65)) if rng.random() < 0.5 else int(rng.choice([1, 3, 8, 9, 16, 24, 32, 40, 64]))
        cout = int(rng.integers(1, 65)) if rng.random() < 0.5 else int(rng.choice([1, 8, 9, 16, 32, 64]))
        H = int(rng.integers(max(1, K if not same else 1), 9))
        W = int(rng.integers(max(1, K if not same else 1), 9))
        if not same and (H < K or W < K):
            continue
        if cin * cout > 600 and rng.random() < 0.7:           # giu thoi gian mo phong
            cin, cout = max(1, cin // 4), max(1, cout // 4)
        if K == 1 and not FIX:
            Ltmp = Layer(K, st, same, 1, 1, H, W, np.zeros((H, W, 1), int), np.zeros((1, 1, 1, 1), int), np.zeros(1, int), 0)
            if Ltmp.oh > 1:
                continue
        if K == 5 and cin > 32 and cout > 32:
            continue
        return K, st, same, cin, cout, H, W


def mk(rng, cfg, **kw):
    K, st, same, cin, cout, H, W = cfg
    return rand_layer(rng, K, st, same, cin, cout, H, W, **kw)


def np_rng(seed):
    return np.random.default_rng(seed)


def new_rng(tag):
    return random.Random(f"{SEED}-{tag}")


async def make_sys(dut, tag):
    rng = new_rng(tag)
    s = await Sys.create(dut, rng)
    return s, np_rng(zlib.crc32(f'{SEED}-{tag}'.encode()))


# --------------------------------------------------------------------- reset
async def do_reset(s, kind="sync", low=3):
    d = s.dut
    s.in_reset = True
    if kind == "late":
        await RisingEdge(d.clk)
        await Timer(7, "ns")
    else:
        await FallingEdge(d.clk)
    d.rst_n.value = 0
    s.w = s.b = s.k = s.p = None
    s.idle_inputs()
    for _ in range(low):
        await FallingEdge(d.clk)
    await FallingEdge(d.clk)
    d.rst_n.value = 1
    s.in_reset = False
    s.out_words = []
    s.outp = OutPat()
    await s.step()


def pick(rng, opts):
    return opts[int(rng.integers(0, len(opts)))]


def timing(rng):
    return dict(wp=pick(rng, [1.0, 1.0, 0.5, 0.1]), bp=pick(rng, [1.0, 1.0, 0.5, 0.1]), sp=pick(rng, [1.0, 1.0, 0.5, 0.1]),
                pp=pick(rng, [1.0, 1.0, 0.6, 0.2, 0.05]), gap=int(rng.integers(0, 4)))


def outpat(rng):
    k = pick(rng, ["always", "always", "prob", "prob"])
    return OutPat(k, p=pick(rng, [0.9, 0.5, 0.15]))


# ===================================================================== TESTS
@cocotb.test()
async def top01_smoke(dut):
    """TOP-01 (REQ-SYS-01, 02): vi du Muc 8 (K=3, VALID, 8->8, 5x5) va ban SAME; output == golden bit-exact."""
    s, nr = await make_sys(dut, "t01")
    for same in (0, 1):
        L = rand_layer(nr, 3, 1, same, 8, 8, 5, 5)
        r = await s.run_layer(L)
        assert r.taps == L.n_taps()
        dut._log.info(f"smoke same={same}: {r.cycles} cycle, {r.taps} tap, {len(r.words)} word")


@cocotb.test()
async def top02_regs(dut):
    """TOP-02 (REQ-CFG-01, 03, 05, REQ-SYS-05; Bang 7.2 #1-#4): sau reset ERROR=1, START bi bo qua; STATUS DONE/BUSY dung; POST_CFG doc ve; cong error = cfg_error."""
    s, nr = await make_sys(dut, "t02")
    st = await s.rd(0x04)
    assert st == 4, f"STATUS sau reset = {st:#x}, ky vong 0x4 (ERROR)"
    assert iv(dut.error) == 1
    assert (await s.rd(0x00)) == 0 and (await s.rd(0x1C)) == 0 and (await s.rd(0xFC)) == 0
    # START khi loi: khong co frame_start, busy van 0
    await s.wr(0x00, 1)
    for _ in range(8):
        await s.step()
        assert iv(dut.busy) == 0
    C.h("C10_err", "err_start_ignored")
    # POST_CFG doc ve
    await s.wr(0x18, 0b1_0111_1_1 & 0x7F)
    v = await s.rd(0x18)
    assert v == (0b1011111 & 0x7F), f"POST_CFG doc {v:#x}"
    await s.wr(0x18, 0)
    # chay 1 layer, kiem STATUS truoc/trong/sau
    L = rand_layer(nr, 3, 1, 1, 8, 8, 6, 6)
    await s.configure(L)
    assert (await s.rd(0x04)) == 0, "ERROR/BUSY/DONE phai bang 0 sau khi cau hinh hop le (chua chay)"
    r = await s.run_layer(L)
    st = await s.rd(0x04)
    assert st == 2, f"STATUS sau DONE = {st:#x}, ky vong DONE = 0x2"
    # START lan sau xoa DONE (kiem o buoc doc sau START)
    L2 = rand_layer(nr, 1, 1, 1, 8, 8, 4, 4) if FIX else rand_layer(nr, 3, 1, 1, 8, 8, 5, 5)
    await s.configure(L2)
    s.w = Stream(L2.weight_words(), 1.0, 512)
    await s.wr(0x00, 1)
    st = await s.rd(0x04)
    assert st & 2 == 0 and st & 1 == 1, f"STATUS sau START = {st:#x}, ky vong BUSY=1, DONE=0"
    # chay tiep layer dang do de khong bo lo trang thai
    s.w.on = True
    s.b = Stream([x & 0xFFFFFFFF for x in L2.bias_words()], 1.0, 32)
    s.p = Stream(L2.pixel_words(), 1.0, 512)
    s.p.on = True
    while not s.w.finished:
        await s.step()
    s.b.on = True
    s.out_words = []
    s.outp = OutPat()
    d0 = s.done_pulses
    while s.done_pulses == d0 or len(s.out_words) < L2.n_out_words():
        await s.step()
        assert s.progress < 3000
    assert s.out_words == L2.out_words()


@cocotb.test()
async def top03_sweep(dut):
    """TOP-03 (REQ-SYS-01, 02, 10, 13, 14): layer ngau nhien (K, stride, pad, Cin 1..64, Cout 1..64, skip, relu_bypass, shift) voi tre nap/ra ngau nhien; moi layer bit-exact."""
    s, nr = await make_sys(dut, "t03")
    for n in range(N_LAYERS):
        cfg = rand_cfg(nr)
        L = mk(nr, cfg, with_skip=bool(nr.integers(0, 2)), relu_bypass=int(nr.integers(0, 2)),
               act_mode=pick(nr, ["full", "full", "relu", "mix"]), wmode=pick(nr, ["full", "full", "mix"]))
        t = timing(nr)
        r = await s.run_layer(L, outp=outpat(nr), **t)
        if t["pp"] <= 0.2:
            C.h("C12_thr", "pix_slow")
        if t["wp"] <= 0.1:
            C.h("C12_thr", "w_slow")
        if t["bp"] <= 0.1:
            C.h("C12_thr", "b_slow")
        if L.skip_en and t["sp"] <= 0.1:
            C.h("C12_thr", "s_slow")
        C.h("C12_thr", "out_rand")
    dut._log.info(f"sweep {N_LAYERS} layer xong")


@cocotb.test()
async def top03b_tiles(dut):
    """TOP-03b (REQ-SYS-10, REQ-CFG-07): moi to hop num_cin_tiles x num_cout_tiles = 1..8 x 1..8 voi lane du (Cin, Cout khong chia het 8); K=3 VALID 3x3 (1 vi tri output)."""
    s, nr = await make_sys(dut, "t03b")
    for ci in range(1, 9):
        for co in range(1, 9):
            cin = 8 * (ci - 1) + int(nr.integers(1, 9))
            cout = 8 * (co - 1) + int(nr.integers(1, 9))
            L = rand_layer(nr, 3, 1, 0, cin, cout, 3, 3, with_skip=bool(nr.integers(0, 2)), relu_bypass=int(nr.integers(0, 2)))
            await s.run_layer(L, outp=outpat(nr), **timing(nr))


@cocotb.test()
async def top03c_cfgs(dut):
    """TOP-03c: du 12 to hop (K, stride, pad_mode) x 2 kich thuoc anh (chan/le), Cin, Cout ngau nhien."""
    s, nr = await make_sys(dut, "t03c")
    for K in (1, 3, 5):
        for st in (1, 2):
            for same in (0, 1):
                for (H, W) in ((9, 8), (7, 10), (K, K)):
                    if K == 1 and not FIX and not (H == 1 or True) :
                        continue
                    cin, cout = int(nr.integers(1, 40)), int(nr.integers(1, 40))
                    L = rand_layer(nr, K, st, same, cin, cout, H, W, with_skip=bool(nr.integers(0, 2)), relu_bypass=int(nr.integers(0, 2)))
                    soft = (K == 1 and not FIX and L.oh > 1)
                    await s.run_layer(L, outp=outpat(nr), soft=soft, **timing(nr))


@cocotb.test()
async def top04_extremes(dut):
    """TOP-04 (REQ-SYS-01, POST-08, 11): cuc tri: act = w = -128, bias +-2^31, skip +-128 voi skip_shift 23, requant_shift 0 va 31, bao hoa hai phia."""
    s, nr = await make_sys(dut, "t04")
    combos = [
        dict(act_mode="min", wmode="min", bias_mode="zero", relu_bypass=0, rshift=0),      # tich +16384, bao hoa tren
        dict(act_mode="min", wmode="max", bias_mode="zero", relu_bypass=1, rshift=0),      # am lon, bao hoa duoi (bypass)
        dict(act_mode="min", wmode="max", bias_mode="zero", relu_bypass=0, rshift=0),      # am -> ReLU ve 0
        dict(act_mode="mix", wmode="mix", bias_mode="big", relu_bypass=1, rshift=24),
        dict(act_mode="mix", wmode="mix", bias_mode="big", relu_bypass=0, rshift=31),
        dict(act_mode="full", wmode="full", bias_mode="big", relu_bypass=1, rshift=31, with_skip=True, skip_shift=23),
        dict(act_mode="full", wmode="min", bias_mode="big", relu_bypass=0, rshift=17, with_skip=True, skip_shift=23),
        dict(act_mode="max", wmode="max", bias_mode="zero", relu_bypass=1, rshift=3, with_skip=True, skip_shift=0),
    ]
    for kw in combos:
        L = rand_layer(nr, 3, 1, 0, 64, 16, 4, 4, **kw)
        r = await s.run_layer(L)
        o = L.out()
        if kw["act_mode"] == "min" and kw["wmode"] == "min":
            C.h("C14_extreme", "act_min")
        if kw["wmode"] == "min":
            C.h("C14_extreme", "w_min")
        if kw["bias_mode"] == "big":
            C.h("C14_extreme", "bias_big")
        if kw.get("skip_shift") == 23:
            C.h("C14_extreme", "skip_extreme_shift23")
        if (o == 127).any():
            C.h("C14_extreme", "sat_hi")
        if (o == -128).any():
            C.h("C14_extreme", "sat_lo")
    # cin = 64 va K = 5 (group 200 tap) voi gia tri cuc tri
    L = rand_layer(nr, 5, 1, 0, 64, 8, 5, 5, act_mode="min", wmode="min", bias_mode="zero", relu_bypass=1, rshift=15)
    await s.run_layer(L)


@cocotb.test()
async def top05_backpressure(dut):
    """TOP-05 (REQ-SYS-09, OI-07): out_ready = 0 keo dai voi group 1 tap (K=1, Cin<=8): ofifo_overflow = 0, FIFO dat 16/16; 'almost_full' dung o ranh gioi group; gia tri van bit-exact."""
    s, nr = await make_sys(dut, "t05")
    cases = [(1, 1, 1, 8, 8, 10, 10), (1, 1, 0, 8, 64, 6, 6), (1, 2, 1, 8, 8, 10, 10), (3, 1, 1, 8, 8, 5, 5), (3, 1, 1, 16, 16, 5, 5), (5, 1, 0, 8, 8, 6, 6)]
    for cfg in cases:
        for hold in (3, 40, 300):
            L = mk(nr, cfg, with_skip=bool(nr.integers(0, 2)), relu_bypass=int(nr.integers(0, 2)))
            s.max_cnt = 0
            if cfg[0] == 1 and not FIX and L.oh > 1:
                r = await s.run_layer(L, outp=OutPat("full_then_burst", hold=hold), soft=True, pp=1.0)
            else:
                r = await s.run_layer(L, outp=OutPat("full_then_burst", hold=hold), pp=1.0)
            if cfg[0] == 1 and cfg[3] <= 8:
                C.h("C8_backpressure", "k1_single_tap_blocked")
            dut._log.info(f"K={cfg[0]} cin={cfg[3]} cout={cfg[4]} hold={hold}: dinh FIFO = {s.max_cnt}/16, {r.cycles} cycle")
    # out_ready khong bao gio len den khi layer xong: FIFO day, FSM tu stall, khong tran
    # out_ready khong bao gio len: FIFO day, FSM tu stall o ranh gioi group, FIFO khong tran (peak <= 16); khong the xong nen cat sau 400 cycle roi reset
    L = mk(nr, (1, 1, 1, 8, 8, 8, 8))
    s.max_cnt = 0
    await s.run_layer(L, outp=OutPat("never"), abort_after=400, expect=False)
    assert s.max_cnt <= 16 and iv(dut.ofifo_overflow) == 0
    dut._log.info(f"out_ready = 0 mai mai: dinh FIFO = {s.max_cnt}/16, tap da phat = {s.taps}")
    await do_reset(s)


@cocotb.test()
async def top06_sequence(dut):
    """TOP-06 (REQ-SYS-13, 14, REQ-FSM-09, REQ-CFG-04; Q-SKIP-03): chuoi layer lien tiep khong reset: skip 1->0->1, nap skip rac khi skip_en = 0, soft_reset con du lieu, soft_reset khi busy bi bo qua."""
    s, nr = await make_sys(dut, "t06")
    prev = None
    for n in range(14):
        sk = n % 2 == 0 if n < 8 else bool(nr.integers(0, 2))
        cfg = rand_cfg(nr)
        L = mk(nr, cfg, with_skip=sk, relu_bypass=int(nr.integers(0, 2)))
        junk = (not sk) and bool(nr.integers(0, 2))
        r = await s.run_layer(L, outp=outpat(nr), junk_skip=junk, **timing(nr))
        if junk:
            C.h("C9_seq", "junk_skip_when_off")
        if prev is not None and prev and not sk:
            C.h("C9_seq", "skip1_to_0")
        if prev is not None and not prev and sk:
            C.h("C9_seq", "skip0_to_1")
        prev = sk
    # nap skip rac khi skip_en = 0 (REQ-SYS-14), co dinh
    L = mk(nr, (3, 1, 1, 8, 8, 5, 5))
    await s.run_layer(L, junk_skip=True)
    C.h('C9_seq', 'junk_skip_when_off')
    # soft_reset khi FIFO con du lieu (host khong lay het)
    L = mk(nr, (3, 1, 0, 8, 8, 4, 4), with_skip=True)          # 2x2 = 4 word: vua trong FIFO
    r = await s.run_layer(L, outp=OutPat("never"), drain_out=False, expect=False)
    assert iv(dut.out_valid) == 1, "FIFO phai con du lieu"
    await s.wr(0x00, 2)
    await s.step()
    assert iv(dut.out_valid) == 0 and iv(dut.ofifo_empty) == 1, "soft_reset khong xoa FIFO"
    C.h("C9_seq", "softreset_with_data")
    # layer ngay sau soft_reset phai dung, khong co word cu
    L = mk(nr, (3, 1, 1, 8, 8, 5, 5))
    await s.run_layer(L)
    # soft_reset trong luc busy: bi bo qua (REQ-CFG-04)
    L = mk(nr, (3, 1, 1, 16, 16, 6, 6), with_skip=True)

    def hook(sm, n):
        return ("w", 0x00, 2) if n in (30, 31, 60, 200) else None
    await s.run_layer(L, outp=outpat(nr), hook=hook)
    C.h("C9_seq", "softreset_ignored_busy")


@cocotb.test()
async def top06b_skipdepth(dut):
    """TOP-06b (REQ-SYS-13, OI-17): skip lon: 1156 word (> 1024) va dung SKIP_DEPTH = 2048 word (run 3 cua ResNet-8), K=3 SAME."""
    s, nr = await make_sys(dut, "t06b")
    for (H, W, cout) in ((34, 34, 8), (32, 32, 16)):
        L = rand_layer(nr, 3, 1, 1, 8, cout, H, W, with_skip=True)
        assert L.n_out_words() > 1024
        await s.run_layer(L, outp=OutPat("prob", p=0.9))
        C.h("C9_seq", "skip_big")


@cocotb.test()
async def top07_reset_mid(dut):
    """TOP-07 (REQ-SYS-04, REQ-POST-06, REQ-OFIFO): reset bat dong bo giua layer (som/muon, nhieu thoi diem): moi thu ve 0, layer ke tiep (cau hinh lai) dung."""
    s, nr = await make_sys(dut, "t07")
    for n in range(12):
        cfg = rand_cfg(nr)
        L = mk(nr, cfg, with_skip=bool(nr.integers(0, 2)))
        await s.run_layer(L, abort_after=int(nr.integers(3, 6 * L.n_taps() // 5 + 40)), outp=outpat(nr), expect=False, **timing(nr))
        await do_reset(s, kind=pick(nr, ["sync", "late"]), low=int(nr.integers(1, 4)))
        for _ in range(4):
            await s.step()
            assert iv(dut.busy) == 0 and iv(dut.out_valid) == 0 and iv(dut.done) == 0, "trang thai khong ve 0 sau reset"
        assert iv(dut.error) == 1, "sau reset cau hinh = 0 nen error = 1"
        C.h("C9_seq", "reset_mid_run")
        L = mk(nr, rand_cfg(nr), with_skip=bool(nr.integers(0, 2)))
        await s.run_layer(L, outp=outpat(nr))


@cocotb.test()
async def top08_cfgerr(dut):
    """TOP-08 (REQ-CFG-03, 06, REQ-SYS-03): tung dieu kien loi cau hinh: error = 1, START bi bo qua (busy = 0, khong frame_start), sua lai thi chay dung."""
    s, nr = await make_sys(dut, "t08")
    base = mk(nr, (3, 1, 1, 8, 8, 5, 5))
    bad = {
        "ksize": lambda L: (0x08, 2 | (1 << 3) | (1 << 5)),
        "stride": lambda L: (0x08, 3 | (3 << 3) | (1 << 5)),
        "cin0": lambda L: (0x0C, 0 | (8 << 8)),
        "cin65": lambda L: (0x0C, 65 | (8 << 8)),
        "cout0": lambda L: (0x0C, 8 | (0 << 8)),
        "cout65": lambda L: (0x0C, 8 | (65 << 8)),
        "h0": lambda L: (0x10, 0 | (5 << 10)),
        "h257": lambda L: (0x10, 257 | (5 << 10)),
        "w0": lambda L: (0x10, 5 | (0 << 10)),
        "w257": lambda L: (0x10, 5 | (257 << 10)),
        "skipshift24": lambda L: (0x18, (1 << 1) | (24 << 2)),
    }
    for name, f in bad.items():
        await s.configure(base)
        a, v = f(base)
        await s.wr(a, v)
        st = await s.rd(0x04)
        assert st & 4, f"{name}: ERROR khong bat (STATUS={st:#x})"
        assert iv(dut.error) == 1
        await s.wr(0x00, 1)
        for _ in range(6):
            await s.step()
            assert iv(dut.busy) == 0, f"{name}: busy = 1 sau START khi loi"
        C.h("C10_err", name)
        C.h("C10_err", "err_start_ignored")
    L = mk(nr, (3, 1, 1, 8, 8, 5, 5))
    await s.run_layer(L)


@cocotb.test()
async def top09_nlbuf04(dut):
    """TOP-09 (N-LBUF-04): cap in_valid ngay o cycle START (vi pham host): do xem in_ready o cycle do va ket qua; layer dau sau reset, sau layer, sau layer bi huy."""
    s, nr = await make_sys(dut, "t09")
    seen = []
    for scenario in ("after_reset", "after_layer", "after_layer", "after_abort", "after_abort"):
        if scenario == "after_abort":
            L0 = mk(nr, rand_cfg(nr))
            await s.run_layer(L0, abort_after=int(nr.integers(5, 40)), expect=False, outp=OutPat("never"))
            await do_reset(s)
        elif scenario == "after_layer":
            await s.run_layer(mk(nr, rand_cfg(nr)))
        L = mk(nr, rand_cfg(nr))
        r = await s.run_layer(L, pix_at_start=True)
        seen.append((scenario, s.start_in_ready, s.start_acc))
        C.h("C11_nlbuf04", "pix_at_start_layer" if scenario == "after_reset" else "pix_at_start_after_layer")
    dut._log.info(f"N-LBUF-04: in_ready o cycle START = {[(a, b) for a, b, c in seen]}, pixel bi nhan = {[c for a, b, c in seen]}")
    assert all(b == 0 for a, b, c in seen), f"in_ready = 1 o cycle START: {seen}"


@cocotb.test()
async def top10_oi02_k1(dut):
    """TOP-10 (OI-02, REQ-SYS-01): layer K = 1 nhieu hang (stride 1, 2; VALID, SAME): ban goc sai du lieu o tap dau hang moi; ban sua dung."""
    s, nr = await make_sys(dut, "t10")
    bad = tot = 0
    for st in (1, 2):
        for same in (0, 1):
            for cin, cout in ((8, 8), (16, 16), (8, 40), (24, 8)):
                L = mk(nr, (1, st, same, cin, cout, 7, 6), with_skip=bool(nr.integers(0, 2)), act_mode="full")
                r = await s.run_layer(L, soft=True, **timing(nr))
                bad += len(r.mismatch)
                tot += len(r.words)
    dut._log.info(f"K=1: {bad}/{tot} word sai (FIX={int(FIX)})")
    if FIX:
        assert bad == 0, f"ban sua van sai {bad} word"
    else:
        assert bad > 0, "OI-02 khong tai hien o muc he thong"


@cocotb.test()
async def top11_resnet(dut):
    """TOP-11 (Muc 7.4, 1.4.2): 9 run ResNet-8 theo bang 7.4. Mac dinh chi run 4, 7 (K=1) va run 9 thu nho; RESNET=1 chay du 9 run, dau vao = ket qua golden cua run truoc."""
    s, nr = await make_sys(dut, "t11")
    specs = {1: (3, 1, 3, 16, 32, 0, 0), 2: (3, 1, 16, 16, 32, 0, 0), 3: (3, 1, 16, 16, 32, 0, 1), 4: (1, 2, 16, 32, 32, 1, 0),
             5: (3, 2, 16, 32, 32, 0, 0), 6: (3, 1, 32, 32, 16, 0, 1), 7: (1, 2, 32, 64, 16, 1, 0), 8: (3, 2, 32, 64, 16, 0, 0),
             9: (3, 1, 64, 64, 8, 0, 1)}
    src_in = {1: None, 2: 1, 3: 2, 4: 3, 5: 3, 6: 5, 7: 6, 8: 6, 9: 8}
    src_skip = {3: 1, 6: 4, 9: 7}
    outs = {}
    runs = list(range(1, 10)) if RESNET else [4, 7]
    tot_t = tot_c = 0
    for run in runs:
        K, st, cin, cout, HW, byp, sk = specs[run]
        if src_in[run] is not None and src_in[run] in outs:
            x = outs[src_in[run]]
        elif cin == 3:
            x = nr.integers(0, 128, size=(HW, HW, 3))
        else:
            x = nr.integers(0, 128, size=(HW, HW, cin))
        w = nr.integers(-128, 128, size=(cout, K, K, cin))
        bias = nr.integers(-3000, 3000, size=cout)
        probe = Layer(K, st, 1, cin, cout, HW, HW, x, w, bias, 0, byp)
        skip = None
        if sk:
            skip = outs[src_skip[run]] if src_skip[run] in outs else nr.integers(0, 128, size=(probe.oh, probe.ow, cout))
            assert skip.shape == (probe.oh, probe.ow, cout), (run, skip.shape)
        L = Layer(K, st, 1, cin, cout, HW, HW, x, w, bias, 0, byp, skip, 0)
        from top_model import pick_shift
        L.rshift = pick_shift(nr, L.total(), byp)
        if sk:
            L.skip_shift = min(23, L.rshift)
        L._acc = None
        r = await s.run_layer(L, pp=1.0, outp=OutPat("always"), soft=not FIX and K == 1)
        outs[run] = L.out()
        C.h("C13_resnet", f"run{run}")
        tot_t += r.taps
        tot_c += r.cycles
        dut._log.info(f"run {run}: {r.taps} tap ({L.n_taps()} ly tuong), {r.cycles} cycle, sai {len(r.mismatch)} word")
    if not FIX and not RESNET:
        pass
    dut._log.info(f"ResNet-8: tong {tot_t} tap, {tot_c} cycle")


@cocotb.test()
async def zz_coverage(dut):
    """Functional coverage phai dat 100% (tru cac bin K=1 nhieu hang o che do ban goc, da biet sai: OI-02)."""
    miss = [k for k, v in C.bins.items() if not v]
    if not FIX:
        miss = [m for m in miss if not (m[0] == "C1_cfg" and m[1].startswith("K1")) and m[0] != "C13_resnet"]
    if not RESNET:
        miss = [m for m in miss if m[0] != "C13_resnet" or m[1] in ("run4", "run7")]
    dut._log.info(f"coverage: {sum(C.bins.values())}/{len(C.bins)} bin; thieu {miss}")
    assert not miss, f"coverage thieu: {miss}"
