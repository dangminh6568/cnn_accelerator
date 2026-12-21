"""cocotb testbench cho post_processing v4.0 (Icarus, 4 trang thai).

Quy uoc thoi gian: cycle m bat dau o canh XUONG F_m. Dau vao cua cycle m duoc lai o F_m,
DUT lay mau o canh len R_m (F_m + 5ns). Dau ra "nhin thay o cycle m" duoc doc o F_m, truoc khi
lai dau vao cua cycle m (= trang thai sau canh len R_{m-1}).  Giao dich vao cycle N ->
quant_valid_out/quant_out o cycle N+3.  skip_en/skip_shift lay o N, relu_bypass o N+1,
requant_shift o N+2 (Muc 6.9).
"""
import os
import random
import sys
from collections import defaultdict

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.types import LogicArray

from post_model import (ACC_MAX, INT32_MAX, INT32_MIN, LANES, QMAX, QMIN, lane_ref, sum_ref,
                        relu_ref, txn_expect, stage1_expect, stage2_expect, PostPipe)

SEED = int(os.environ.get("SEED", "1"))
N_RAND = int(os.environ.get("N_RAND", "30000"))
PORT_ONLY = os.environ.get("PORT_ONLY", "0") == "1"
X = object()          # gia tri X khi lai dau vao

# ---------------------------------------------------------------- tien ich bit
def pack(vals, w):
    m = (1 << w) - 1
    r = 0
    for j, v in enumerate(vals):
        r |= (v & m) << (j * w)
    return r


def unpack(val, w, n):
    out = []
    for j in range(n):
        x = (val >> (j * w)) & ((1 << w) - 1)
        out.append(x - (1 << w) if x >> (w - 1) else x)
    return out


def resolvable(sig):
    return sig.value.is_resolvable


# ---------------------------------------------------------------- coverage
class Cov:
    def __init__(self):
        self.hit = defaultdict(set)
        self.exp = defaultdict(set)
        e = self.exp
        for c in ("relu_zeroed", "zero", "pos_mid", "pos_127", "pos_sat"):
            e["P1_outcome"].add((c, 0))
        for c in ("zero", "pos_mid", "pos_127", "pos_sat", "neg_mid", "neg_128", "neg_sat"):
            e["P1_outcome"].add((c, 1))
        e["P2_requant_shift"] = {"0", "1", "2-7", "8-15", "16-23", "24-30", "31"}
        for sb in ("0", "1-7", "8-15", "16-22", "23"):
            for sc in ("-128", "neg", "0", "pos", "127"):
                e["P3_skip"].add((sb, sc))
        e["P3_skip"] |= {"off_zero", "off_garbage"}
        e["P4_sum_extreme"] = {"ge_2p31", "int32_pos", "zero", "int32_neg", "lt_m2p31"}
        for ln in range(LANES):
            for oc in ("zero", "mid_pos", "127", "neg"):
                e["P5_lane_outcome"].add((ln, oc))
        for k in ("run1", "run2-3", "run4-8", "run9+", "gap1", "gap2-3", "gap4-8", "gap9+"):
            e["P6_valid_pattern"].add(k)
        for ph in ("early", "late"):
            for st in range(8):
                e["P7_reset_inflight"].add((ph, st))
        for fld in ("skip_en", "skip_shift", "relu_bypass", "requant_shift"):
            for off in (-1, 0, 1, 2, 3):
                e["P8_cfg_timing"].add((fld, off))
        e["P9_x"] = {"x_garbage_invalid", "x_skip_off", "x_reset_inputs", "x_cfg_idle"}

    def h(self, g, k):
        self.hit[g].add(k)

    def missing(self):
        return {g: sorted(map(str, self.exp[g] - self.hit[g])) for g in self.exp
                if self.exp[g] - self.hit[g]}

    def summary(self):
        return {g: f"{len(self.hit[g] & self.exp[g])}/{len(self.exp[g])}" for g in self.exp}


COV = Cov()
ALL_BENCH = []


def _bin_len(n, pre):
    return f"{pre}1" if n == 1 else f"{pre}2-3" if n <= 3 else f"{pre}4-8" if n <= 8 else f"{pre}9+"


def cov_txn(e, i1, i2):
    s_en, s_sh = e["skip_en"], e["skip_shift"]
    byp, rs = i1["relu_bypass"], i2["requant_shift"]
    for j in range(LANES):
        sk = e["skip"][j] if e["skip"] is not None else 0
        s = sum_ref(e["acc"][j], e["bias"][j], sk, s_en, s_sh)
        a = relu_ref(s, byp)
        sh = a >> rs
        if not byp and s < 0:
            c = "relu_zeroed"
        elif sh == 0:
            c = "zero"
        elif 0 < sh < 127:
            c = "pos_mid"
        elif sh == 127:
            c = "pos_127"
        elif sh > 127:
            c = "pos_sat"
        elif -127 <= sh < 0:
            c = "neg_mid"
        elif sh == -128:
            c = "neg_128"
        else:
            c = "neg_sat"
        COV.h("P1_outcome", (c, 1 if byp else 0))
        o = lane_ref(e["acc"][j], e["bias"][j], sk, s_en, s_sh, byp, rs)
        COV.h("P5_lane_outcome", (j, "zero" if o == 0 else "127" if o == 127 else "neg" if o < 0 else "mid_pos"))
        COV.h("P4_sum_extreme",
              "ge_2p31" if s >= 1 << 31 else "lt_m2p31" if s < -(1 << 31) else
              "zero" if s == 0 else "int32_pos" if s > 0 else "int32_neg")
        if s_en:
            sb = "0" if s_sh == 0 else "1-7" if s_sh <= 7 else "8-15" if s_sh <= 15 else "16-22" if s_sh <= 22 else "23"
            sc = "-128" if sk == -128 else "neg" if sk < 0 else "0" if sk == 0 else "127" if sk == 127 else "pos"
            COV.h("P3_skip", (sb, sc))
        else:
            COV.h("P3_skip", "off_garbage" if sk != 0 else "off_zero")
    COV.h("P2_requant_shift", "0" if rs == 0 else "1" if rs == 1 else "2-7" if rs <= 7 else
          "8-15" if rs <= 15 else "16-23" if rs <= 23 else "31" if rs == 31 else "24-30")


# ---------------------------------------------------------------- sinh dau vao
def vec(v):
    if v is X:
        return None
    if isinstance(v, int):
        return [v] * LANES
    return list(v)


def mk(valid=1, acc=0, bias=0, skip=0, skip_en=0, skip_shift=0, relu_bypass=0, requant_shift=0):
    return dict(valid=valid, acc=vec(acc), bias=vec(bias), skip=vec(skip), skip_en=skip_en,
                skip_shift=skip_shift, relu_bypass=relu_bypass, requant_shift=requant_shift)


def rand_garbage(rng):
    return dict(acc=[rng.randint(INT32_MIN, INT32_MAX) for _ in range(LANES)],
                bias=[rng.randint(INT32_MIN, INT32_MAX) for _ in range(LANES)],
                skip=[rng.randint(-128, 127) for _ in range(LANES)])


def rand_target(rng, shift):
    st = rng.choice([-129, -128, -127, -1, 0, 1, 126, 127, 128,
                     rng.randint(-300, 300), rng.randint(-(1 << 20), 1 << 20)])
    low = rng.choice([0, (1 << shift) - 1, rng.randrange(1 << shift)])
    t = (st << shift) + low
    lim = (1 << 32) - 1
    if abs(t) > lim:
        t = rng.randint(-(1 << 31), 1 << 31)
    return t


def decompose(rng, t, skip_en, skip_shift, skip):
    """Chia tong muc tieu t thanh acc (trong dai hop le) + bias (int32) + skip_term."""
    rem = t - ((skip << skip_shift) if skip_en else 0)
    acc = 0 if rng.random() < 0.3 else rng.randint(-ACC_MAX, ACC_MAX)
    bias = rem - acc
    if not INT32_MIN <= bias <= INT32_MAX:
        acc = max(-ACC_MAX, min(ACC_MAX, rem))
        bias = max(INT32_MIN, min(INT32_MAX, rem - acc))
    return acc, bias


def rand_txn(rng, cfg=None, targeted=True):
    """Giao dich ngau nhien. cfg: dict ghi de skip_en/skip_shift/relu_bypass/requant_shift."""
    c = dict(skip_en=rng.randint(0, 1), skip_shift=rng.randint(0, 23),
             relu_bypass=rng.randint(0, 1), requant_shift=rng.randint(0, 31))
    if cfg:
        c.update(cfg)
    acc, bias, skip = [], [], []
    for _ in range(LANES):
        sk = rng.choice([-128, 127, 0, rng.randint(-128, 127)])
        if targeted and rng.random() < 0.85:
            a, b = decompose(rng, rand_target(rng, c["requant_shift"]), c["skip_en"], c["skip_shift"], sk)
        else:
            a, b = rng.randint(-ACC_MAX, ACC_MAX), rng.randint(INT32_MIN, INT32_MAX)
        acc.append(a), bias.append(b), skip.append(sk)
    return dict(valid=1, acc=acc, bias=bias, skip=skip, **c)


# ---------------------------------------------------------------- bench
class Bench:
    def __init__(self, dut, rng):
        self.d, self.rng = dut, rng
        self.hist, self.m = {}, 0
        self.rst_low = True
        self.q_state = [0] * LANES
        self.pipe = PostPipe()
        self.armed = False
        self.checks = True
        self.soft = []
        self.run_len = self.gap_len = 0
        self.n_checked_valid = 0
        self.n_cycles = 0
        ALL_BENCH.append(self)

    @classmethod
    async def create(cls, dut, rng, x_init=False):
        self = cls(dut, rng)
        d = dut
        d.rst_n.value = 0
        self._drive(mk(valid=0) if not x_init else
                    mk(valid=0, acc=X, bias=X, skip=X, skip_en=X, skip_shift=X, relu_bypass=X, requant_shift=X))
        cocotb.start_soon(Clock(d.clk, 10, unit="ns").start())
        await FallingEdge(d.clk)
        for _ in range(3):          # giu reset 3 cycle
            await self.cycle(mk(valid=0))
        self.armed = True
        await self.cycle(mk(valid=0), rst="release")
        return self

    # ---- lai dau vao
    def _sv(self, sig, val, w):
        sig.value = LogicArray("X" * w) if val is X or val is None else val

    def _drive(self, inp):
        d = self.d
        # chong loi testbench: gia tri phai nam trong dai cua bus (tranh bi cat bit am tham)
        for name, lo, hi in (("acc", INT32_MIN, INT32_MAX), ("bias", INT32_MIN, INT32_MAX), ("skip", -128, 127)):
            for v in (inp[name] or []):
                assert lo <= v <= hi, f"testbench: {name}={v} ngoai dai [{lo},{hi}]"
        assert inp["skip_shift"] is None or inp["skip_shift"] is X or 0 <= inp["skip_shift"] <= 31
        self._sv(d.acc_valid_in, inp["valid"], 1)
        d.acc_flat.value = LogicArray("X" * 256) if inp["acc"] is None else pack(inp["acc"], 32)
        d.bias_flat.value = LogicArray("X" * 256) if inp["bias"] is None else pack(inp["bias"], 32)
        d.skip_flat.value = LogicArray("X" * 64) if inp["skip"] is None else pack(inp["skip"], 8)
        for name, w in (("skip_en", 1), ("skip_shift", 5), ("relu_bypass", 1), ("requant_shift", 5)):
            self._sv(getattr(d, name), inp[name], w)

    # ---- doc dau ra
    def _snap(self):
        d = self.d
        return (str(d.quant_valid_out.value), str(d.quant_flat.value))

    def _fail(self, msg):
        raise AssertionError(f"[cycle {self.m}] {msg}")

    def _check_outputs(self):
        d, m = self.d, self.m
        if not resolvable(d.quant_valid_out):
            self._fail("quant_valid_out chua X/Z")
        v = int(d.quant_valid_out.value)
        ev, eo = txn_expect(self.hist, m)
        if v != ev:
            self._fail(f"quant_valid_out={v}, mong doi {ev} (REQ-POST-02/03)")
        if ev:
            if not resolvable(d.quant_flat):
                self._fail("quant_out chua X/Z khi valid=1 (REQ-POST-07)")
            got = unpack(int(d.quant_flat.value), 8, LANES)
            if got != eo:
                e = self.hist[m - 3]
                self._fail(f"quant_out sai: got={got} exp={eo}\n  txn(m-3)={e}\n  relu_bypass@m-2="
                           f"{self.hist[m-2]['relu_bypass']} requant_shift@m-1={self.hist[m-1]['requant_shift']}")
            self.q_state = eo
            self.n_checked_valid += 1
            cov_txn(self.hist[m - 3], self.hist[m - 2], self.hist[m - 1])
        else:
            if not resolvable(d.quant_flat):
                self.soft.append(f"[cycle {m}] quant_out la X khi valid=0")
            elif unpack(int(d.quant_flat.value), 8, LANES) != self.q_state:
                self.soft.append(f"[cycle {m}] quant_out khong giu gia tri cu khi valid=0")
        if not PORT_ONLY:
            self._check_internal()

    def _check_internal(self):
        d, m = self.d, self.m
        for sig, k in ((d.dbg_v1, 1), (d.dbg_v2, 2)):
            if not resolvable(sig):
                self._fail(f"co valid noi bo tang {k} chua X")
        e1 = self.hist.get(m - 1)
        e2 = self.hist.get(m - 2)
        x1 = 1 if (e1 and e1["eff"]) else 0
        x2 = 1 if (e2 and e2["eff"]) else 0
        if int(d.dbg_v1.value) != x1:
            self._fail("bias_in_done khong bang acc_valid_in tre 1 cycle")
        if int(d.dbg_v2.value) != x2:
            self._fail("relu_done khong bang acc_valid_in tre 2 cycle")
        if x1:
            exp = stage1_expect(self.hist, m)
            got = unpack(int(d.dbg_sum_flat.value), 33, LANES)
            if got != exp:
                self._fail(f"sum (tang 1) sai: got={got} exp={exp}")
        if x2:
            exp = stage2_expect(self.hist, m)
            got = unpack(int(d.dbg_relu_flat.value), 33, LANES)
            if got != exp:
                self._fail(f"relu_out (tang 2) sai: got={got} exp={exp}")

    def _assert_reset(self, phase):
        d, m = self.d, self.m
        # trang thai pipeline luc bat dau reset (de coverage): (v1, v2, vout)
        off = (1, 2, 3) if phase == "early" else (0, 1, 2)
        st = 0
        for k, o in enumerate(off):
            h = self.hist.get(m - o)
            if h and h["eff"]:
                st |= 1 << k
        COV.h("P7_reset_inflight", (phase, st))
        d.rst_n.value = 0
        self.rst_low = True
        for h in self.hist.values():
            h["eff"] = False
        self.q_state = [0] * LANES

    async def _check_reset_effect(self):
        d = self.d
        await Timer(1, "ns")
        if not resolvable(d.quant_valid_out) or int(d.quant_valid_out.value) != 0:
            self._fail("reset bat dong bo khong dua quant_valid_out ve 0 ngay (REQ-POST-06)")
        if not PORT_ONLY and (int(d.dbg_v1.value) or int(d.dbg_v2.value)):
            self._fail("reset bat dong bo khong xoa co valid noi bo (REQ-POST-06)")
        if (not resolvable(d.quant_flat)) or int(d.quant_flat.value) != 0:
            self.soft.append(f"[cycle {self.m}] quant_out khong ve 0 sau reset")

    # ---- mot cycle
    async def cycle(self, inp, rst=None):
        d = self.d
        if self.armed and self.checks:
            self._check_outputs()
        if rst == "assert_early":
            self._assert_reset("early")
            await self._check_reset_effect()
        elif rst == "release":
            d.rst_n.value = 1
            self.rst_low = False
        snap = self._snap()
        self._drive(inp)
        eff = bool(inp["valid"]) and not self.rst_low
        self.hist[self.m] = dict(inp, eff=eff)
        self.hist.pop(self.m - 8, None)
        if inp["valid"] is True or inp["valid"] == 1:
            if self.gap_len:
                COV.h("P6_valid_pattern", _bin_len(self.gap_len, "gap"))
                self.gap_len = 0
            self.run_len += 1
        else:
            if self.run_len:
                COV.h("P6_valid_pattern", _bin_len(self.run_len, "run"))
                self.run_len = 0
            self.gap_len += 1
        await Timer(1, "ns")
        if self.armed and self.checks and self._snap() != snap:     # khong co duong to hop vao->ra
            self._fail("dau ra doi trong cung cycle sau khi doi dau vao (co duong to hop?)")
        if rst == "assert_late":
            await Timer(6, "ns")
            self._assert_reset("late")
            await self._check_reset_effect()
        await FallingEdge(d.clk)
        self.m += 1
        self.n_cycles += 1

    async def drain(self, n=6, **kw):
        for _ in range(n):
            await self.cycle(mk(valid=0, **kw))

    async def run(self, txns, gap=0):
        for t in txns:
            await self.cycle(t)
            for _ in range(gap):
                await self.cycle(mk(valid=0, **rand_garbage(self.rng)))
        await self.drain()


def new_rng(name):
    return random.Random(f"{SEED}-{name}")


# ================================================================= TESTS
@cocotb.test()
async def post01_fingerprint_and_lanes(dut):
    """POST-01: moi lane mot gia tri rieng; walking-one tung lane cho acc/bias/skip."""
    b = await Bench.create(dut, new_rng("p01"))
    fp = mk(acc=[200 + 20 * j for j in range(8)], skip=[3 * j for j in range(8)], skip_en=1,
            skip_shift=3, requant_shift=2)
    exp = txn_expect({-3: dict(fp, eff=True), -2: dict(fp, eff=True), -1: dict(fp, eff=True)}, 0)[1]
    assert len(set(exp)) == 8, f"dau van tay phai co 8 gia tri khac nhau: {exp}"
    txns = [fp]
    for k in range(8):
        for field in ("acc", "bias", "skip"):
            v = {"acc": [0] * 8, "bias": [0] * 8, "skip": [0] * 8}
            v[field][k] = {"acc": 1000, "bias": 1000, "skip": 100}[field]
            txns.append(mk(skip_en=1, skip_shift=1, **v))
            v2 = {"acc": [0] * 8, "bias": [0] * 8, "skip": [0] * 8}
            v2[field][k] = {"acc": -1000, "bias": -1000, "skip": -100}[field]
            txns.append(mk(skip_en=1, skip_shift=1, relu_bypass=1, **v2))
    await b.run(txns)


@cocotb.test()
async def post02_relu(dut):
    """POST-02: ReLU quanh 0, relu_bypass 0/1, nhieu requant_shift."""
    b = await Bench.create(dut, new_rng("p02"))
    txns = []
    for byp in (0, 1):
        for rs in (0, 1, 3):
            for base in range(-6, 7):
                txns.append(mk(acc=[base * (1 << rs) + j - 3 for j in range(8)], relu_bypass=byp, requant_shift=rs))
    await b.run(txns)


@cocotb.test()
async def post03_saturation_edges(dut):
    """POST-03: 126/127/128 va -129/-128/-127 voi moi requant_shift 0..31, bypass 0/1, low-bit khac nhau."""
    rng = new_rng("p03")
    b = await Bench.create(dut, rng)
    targets = [-129, -128, -127, 126, 127, 128, -1, 0, 1]
    txns = []
    for rs in range(32):
        for byp in (0, 1):
            for lowmode in (0, 1, 2):
                acc, bias = [], []
                for j in range(8):
                    st = targets[(j + rs + lowmode) % len(targets)]
                    low = 0 if lowmode == 0 else (1 << rs) - 1 if lowmode == 1 else rng.randrange(1 << rs)
                    a, bi = decompose(rng, (st << rs) + low, 0, 0, 0)
                    acc.append(a), bias.append(bi)
                txns.append(mk(acc=acc, bias=bias, relu_bypass=byp, requant_shift=rs))
    await b.run(txns)


@cocotb.test()
async def post04_floor_negative(dut):
    """POST-04 (REQ-POST-11): dich phai so hoc voi so am khi relu_bypass=1; -1>>>1=-1."""
    b = await Bench.create(dut, new_rng("p04"))
    txns = [mk(acc=-1, relu_bypass=1, requant_shift=1)]
    for rs in range(0, 10):
        for base in range(-300, 301, 8):
            txns.append(mk(acc=[base + j for j in range(8)], relu_bypass=1, requant_shift=rs))
    await b.run(txns)


@cocotb.test()
async def post05_skip(dut):
    """POST-05: skip_shift 0..23 x skip cuc tri; skip_en=0 bo qua skip (ca khi skip rac)."""
    rng = new_rng("p05")
    b = await Bench.create(dut, rng)
    txns = []
    for ss in range(24):
        for sk in (-128, -1, 0, 1, 127, rng.randint(-128, 127)):
            for byp in (0, 1):
                skips = [sk if j % 2 == 0 else rng.randint(-128, 127) for j in range(8)]
                acc, bias = [], []
                for j in range(8):                      # dua tong gan vung khong bao hoa
                    rs = min(31, max(0, ss + 3))
                    a, bi = decompose(rng, rand_target(rng, rs), 1, ss, skips[j])
                    acc.append(a), bias.append(bi)
                txns.append(mk(acc=acc, bias=bias, skip=skips, skip_en=1, skip_shift=ss,
                               relu_bypass=byp, requant_shift=min(31, ss + 3)))
                # cung du lieu nhung skip_en = 0 -> skip phai bi bo qua
                txns.append(mk(acc=acc, bias=bias, skip=skips, skip_en=0, skip_shift=ss,
                               relu_bypass=byp, requant_shift=min(31, ss + 3)))
    await b.run(txns)


@cocotb.test()
async def post05b_skip_off_shift_garbage(dut):
    """POST-05b: skip_en=0 thi skip_shift (ke ca 24..31 hoac X) va skip_in (ke ca X) deu bi bo qua
    (REQ-POST-10; REQ-CFG-06 chi chan skip_shift > 23 khi skip_en=1)."""
    rng = new_rng("p05b")
    b = await Bench.create(dut, rng)
    txns = []
    for ss in list(range(24, 32)) + [X]:
        for _ in range(12):
            t = rand_txn(rng, dict(skip_en=0))
            t["skip_shift"] = ss
            if rng.random() < 0.4:
                t["skip"] = None                     # skip_in = X
            txns.append(t)
    await b.run(txns)


@cocotb.test()
async def post06_range_extremes(dut):
    """POST-06: cuc tri acc/bias/skip -> sum den ~3.2e9 / -3.2e9 (can bit thu 33), moi requant_shift."""
    b = await Bench.create(dut, new_rng("p06"))
    corners = []
    for acc in (ACC_MAX, -ACC_MAX, 0):
        for bias in (INT32_MAX, INT32_MIN, 0, 1, -1):
            for sk, ss in ((127, 23), (-128, 23), (127, 0), (-128, 0), (0, 0)):
                corners.append((acc, bias, sk, ss))
    exact = [(1, INT32_MAX, 0, 0), (0, (1 << 31) - 1, 0, 0), (0, -(1 << 31), 0, 0), (-1, -(1 << 31), 0, 0),
             (0, (1 << 31) - 1, 1, 0), (0, (1 << 31) - 1, 127, 23), (1, -(1 << 31), -128, 23)]
    allc = exact + corners
    txns = []
    for rs in (0, 1, 7, 8, 23, 24, 25, 30, 31):
        for byp in (0, 1):
            for i in range(0, len(allc), 8):
                chunk = (allc[i:i + 8] + allc[:8])[:8]
                # skip_shift la chung cho ca vector -> nhom theo ss
                for ss_sel in (0, 23):
                    txns.append(mk(acc=[x[0] for x in chunk], bias=[x[1] for x in chunk],
                                   skip=[x[2] for x in chunk], skip_en=1, skip_shift=ss_sel,
                                   relu_bypass=byp, requant_shift=rs))
    await b.run(txns)


@cocotb.test()
async def post07_valid_stream(dut):
    """POST-07: 1 giao dich/cycle lien tuc, run/gap ngau nhien, xung don, du lieu rac khi valid=0."""
    rng = new_rng("p07")
    b = await Bench.create(dut, rng)
    cfg = dict(skip_en=1, skip_shift=5, relu_bypass=0, requant_shift=6)
    for _ in range(300):                                    # lien tuc 1/cycle
        await b.cycle(rand_txn(rng, cfg))
    await b.drain()
    for runlen in (1, 2, 3, 4, 7, 8, 9, 15, 16, 17):
        for gap in (1, 2, 3, 4, 5, 8, 9, 12):
            for _ in range(runlen):
                await b.cycle(rand_txn(rng, cfg))
            for _ in range(gap):
                await b.cycle(mk(valid=0, **rand_garbage(rng)))
    for _ in range(100):                                    # xung don le
        await b.cycle(rand_txn(rng, cfg))
        for _ in range(rng.randint(1, 5)):
            await b.cycle(mk(valid=0, **rand_garbage(rng)))
    await b.drain()


@cocotb.test()
async def post09_cfg_timing(dut):
    """POST-09: moc doc cau hinh: skip_en/skip_shift@N, relu_bypass@N+1, requant_shift@N+2.
    Dao tung truong o cac cycle N-1..N+3: ket qua phai doi DUNG tai moc cua tang, khong doi o cho khac."""
    rng = new_rng("p09")
    b = await Bench.create(dut, rng)
    stage_off = dict(skip_en=0, skip_shift=0, relu_bypass=1, requant_shift=2)
    base = dict(skip_en=1, skip_shift=4, relu_bypass=0, requant_shift=3)
    flip = dict(skip_en=0, skip_shift=9, relu_bypass=1, requant_shift=5)
    # du lieu khien moi truong deu "nhay cam": am (ReLU tac dong), skip khac 0, tong khong bao hoa
    acc = [-700 + 37 * j for j in range(8)]
    bias = [-300 + 11 * j for j in range(8)]
    skip = [-90 + 25 * j for j in range(8)]
    for fld in base:
        sensitive_off = None
        results = {}
        for off in (-1, 0, 1, 2, 3):
            hist = {}
            seq = []
            for c in range(-2, 7):                      # cycle -2..6, giao dich o cycle 0
                cfg = dict(base)
                if c == off:
                    cfg[fld] = flip[fld]
                seq.append(mk(valid=1 if c == 0 else 0, acc=acc if c == 0 else 0, bias=bias if c == 0 else 0,
                              skip=skip if c == 0 else 0, **cfg))
            for t in seq:
                await b.cycle(t)
            await b.drain()
            COV.h("P8_cfg_timing", (fld, off))
            # ket qua mong doi do model tinh theo moc tang; kiem tra tinh nhay cam:
            h = {idx - 2: dict(t, eff=t["valid"] == 1) for idx, t in enumerate(seq)}   # cycle = idx-2
            for i in range(-6, 12):
                h.setdefault(i, dict(mk(valid=0, **base), eff=False))
            results[off] = txn_expect(h, 3)[1]
        stage = {"skip_en": 0, "skip_shift": 0, "relu_bypass": 1, "requant_shift": 2}[fld]
        ref = results[-1]
        for off, r in results.items():
            if off == stage:
                assert r != ref, f"stimulus vo hieu: dao {fld} tai moc tang ({stage}) khong doi ket qua"
            else:
                assert r == ref, f"model: {fld} dao o off={off} lam doi ket qua ngoai moc tang {stage}"


@cocotb.test()
async def post10_reset(dut):
    """POST-10: reset bat dong bo (REQ-POST-06): 8 trang thai pipeline x {truoc canh len, sau canh len}."""
    rng = new_rng("p10")
    b = await Bench.create(dut, rng)
    cfg = dict(skip_en=1, skip_shift=2, relu_bypass=0, requant_shift=3)
    for phase in ("early", "late"):
        for pat in range(8):
            await b.drain(6)
            bits = [(pat >> k) & 1 for k in range(3)]
            for k, bit in enumerate(bits):
                t = rand_txn(rng, cfg) if bit else mk(valid=0, **rand_garbage(rng))
                await b.cycle(t, rst="assert_late" if (phase == "late" and k == 2) else None)
            if phase == "early":
                await b.cycle(mk(valid=0, **rand_garbage(rng)), rst="assert_early")
            for _ in range(2):                              # giu reset, van dua valid=1
                await b.cycle(rand_txn(rng, cfg))
            await b.cycle(rand_txn(rng, cfg), rst="release")  # giao dich dau tien sau reset
            await b.drain(8)
    # reset giua dong chay lien tuc
    for _ in range(40):
        for _ in range(rng.randint(3, 9)):
            await b.cycle(rand_txn(rng, cfg))
        await b.cycle(rand_txn(rng, cfg), rst=rng.choice(["assert_early", "assert_late"]))
        for _ in range(rng.randint(1, 3)):
            await b.cycle(rand_txn(rng, cfg))
        await b.cycle(rand_txn(rng, cfg), rst="release")
        await b.drain(6)


@cocotb.test()
async def post11_x_propagation(dut):
    """POST-11 (Icarus): X khong anh huong ket qua; REQ-POST-05/07/10."""
    rng = new_rng("p11")
    b = await Bench.create(dut, rng, x_init=True)           # reset khi MOI dau vao la X
    COV.h("P9_x", "x_reset_inputs")
    cfg = dict(skip_en=0, skip_shift=3, relu_bypass=0, requant_shift=4)
    # a) valid=0 voi acc/bias/skip = X
    txns = []
    for _ in range(40):
        txns.append(rand_txn(rng, cfg))
        for _ in range(rng.randint(1, 4)):
            txns.append(mk(valid=0, acc=X, bias=X, skip=X, **cfg))
    # b) skip_en=0, skip = X, valid=1 (REQ-POST-10)
    for _ in range(60):
        t = rand_txn(rng, dict(skip_en=0))
        t["skip"] = None
        txns.append(t)
    await b.run(txns)
    COV.h("P9_x", "x_garbage_invalid")
    COV.h("P9_x", "x_skip_off")
    # c) cau hinh X o cycle ma khong tang nao doc (kiem mem: spec khong cam ket)
    n_before = len(b.soft)
    for _ in range(40):
        t = rand_txn(rng)
        n = [mk(valid=0, skip_en=X, relu_bypass=X, requant_shift=X, skip_shift=X) for _ in range(4)]
        await b.cycle(dict(t))
        await b.cycle(dict(n[0], relu_bypass=t["relu_bypass"], requant_shift=X, skip_en=X, skip_shift=X))
        await b.cycle(dict(n[1], relu_bypass=X, requant_shift=t["requant_shift"], skip_en=X, skip_shift=X))
        await b.cycle(n[2])
        await b.drain(4)
    COV.h("P9_x", "x_cfg_idle")
    dut._log.info(f"POST-11c: cau hinh X ngoai moc doc -> {len(b.soft) - n_before} canh bao mem")


@cocotb.test()
async def post12_random(dut):
    """POST-12: ngau nhien rang buoc, mat do valid / tan suat doi cau hinh thay doi theo giai doan."""
    rng = new_rng("p12")
    b = await Bench.create(dut, rng)
    cfg = dict(skip_en=1, skip_shift=3, relu_bypass=0, requant_shift=5)
    pv, pchg = 1.0, 0.0
    for n in range(N_RAND):
        if n % 250 == 0:
            pv = rng.choice([1.0, 0.8, 0.5, 0.2, 0.05])
            pchg = rng.choice([0.0, 0.0, 0.02, 0.3, 1.0])
        if rng.random() < pchg:
            cfg = dict(skip_en=rng.randint(0, 1), skip_shift=rng.randint(0, 23),
                       relu_bypass=rng.randint(0, 1), requant_shift=rng.choice([rng.randint(0, 31), 0, 31, 8, 24]))
        if rng.random() < pv:
            await b.cycle(rand_txn(rng, cfg, targeted=rng.random() < 0.9))
        else:
            g = rand_garbage(rng)
            await b.cycle(dict(mk(valid=0, skip_en=cfg["skip_en"], skip_shift=cfg["skip_shift"],
                                  relu_bypass=cfg["relu_bypass"], requant_shift=cfg["requant_shift"]), **g))
    await b.drain()


@cocotb.test()
async def post12b_random_with_reset(dut):
    """POST-12b: ngau nhien co reset bat dong bo bat ky luc nao."""
    rng = new_rng("p12b")
    b = await Bench.create(dut, rng)
    n = 0
    while n < N_RAND // 3:
        for _ in range(rng.randint(5, 60)):
            await b.cycle(rand_txn(rng) if rng.random() < 0.7 else mk(valid=0, **rand_garbage(rng)))
            n += 1
        await b.cycle(rand_txn(rng), rst=rng.choice(["assert_early", "assert_late"]))
        for _ in range(rng.randint(0, 3)):
            await b.cycle(rand_txn(rng))
        await b.cycle(rand_txn(rng), rst="release")
        n += 3
    await b.drain()


@cocotb.test()
async def post13_v3_compat(dut):
    """POST-13 (REQ-SYS-15, phan post_processing): relu_bypass=0, skip_en=0 -> cong thuc v3.0 doc lap, [0,127]."""
    rng = new_rng("p13")
    b = await Bench.create(dut, rng)

    def v3(acc, bias, rs):
        s = acc + bias
        s = s if s >= 0 else 0
        return min(127, s >> rs)

    txns = []
    for _ in range(600):
        t = rand_txn(rng, dict(skip_en=0, relu_bypass=0))
        e = [lane_ref(t["acc"][j], t["bias"][j], t["skip"][j], 0, t["skip_shift"], 0, t["requant_shift"]) for j in range(8)]
        w = [v3(t["acc"][j], t["bias"][j], t["requant_shift"]) for j in range(8)]
        assert e == w and all(0 <= x <= 127 for x in w)
        txns.append(t)
    await b.run(txns)


@cocotb.test()
async def post14_out_of_contract(dut):
    """POST-14 (ghi nhan, khong phai yeu cau): acc ngoai dai Muc 4.3 + bias/skip cuc tri co the tran 33 bit."""
    b = await Bench.create(dut, new_rng("p14"))
    b.checks = False
    acc, bias, sk, ss = INT32_MAX, INT32_MAX, 127, 23
    ideal = sum_ref(acc, bias, sk, 1, ss)
    await b.cycle(mk(acc=acc, bias=bias, skip=sk, skip_en=1, skip_shift=ss, relu_bypass=1, requant_shift=0))
    for _ in range(5):
        await b.cycle(mk(valid=0, skip_en=1, skip_shift=ss, relu_bypass=1, requant_shift=0))
    if not PORT_ONLY and resolvable(dut.dbg_relu_flat):
        got = unpack(int(dut.dbg_relu_flat.value), 33, LANES)[0]
    else:
        got = None
    wrapped = ((ideal + (1 << 32)) % (1 << 33)) - (1 << 32)
    dut._log.info(f"POST-14: acc=INT32_MAX bias=INT32_MAX skip=127<<23: ideal={ideal} (>2^32-1={2**32-1}), "
                  f"wrap33={wrapped}; |acc| bat buoc <= {ACC_MAX} (Muc 4.3)")
    b.checks = True


@cocotb.test()
async def zz_coverage_and_soft(dut):
    """Tong ket: functional coverage 100% va danh sach canh bao mem."""
    if os.environ.get("COCOTB_TEST_FILTER"):
        return
    miss = COV.missing()
    soft = [s for b in ALL_BENCH for s in b.soft]
    dut._log.info(f"THONG KE: {sum(b.n_cycles for b in ALL_BENCH)} cycle, "
                  f"{sum(b.n_checked_valid for b in ALL_BENCH)} giao dich valid duoc so khop "
                  f"(x8 lane), PORT_ONLY={int(PORT_ONLY)}")
    dut._log.info(f"SOFT_WARNINGS={len(soft)} " + (str(soft[:5]) if soft else ""))
    dut._log.info("FUNCTIONAL COVERAGE: " + str(COV.summary()))
    assert not miss, f"coverage con thieu: {miss}"
    dut._log.info("ALL_COV=1")
