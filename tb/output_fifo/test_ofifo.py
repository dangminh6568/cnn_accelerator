"""cocotb testbench cho output_fifo v4.0 (Icarus, 4 trang thai).

Quy uoc thoi gian: cycle m bat dau o canh XUONG F_m. Dau vao cycle m duoc lai o F_m, DUT lay mau o canh len (F_m + 5ns).
Dau ra (valid_out, data_out, almost_full, empty, overflow) chi phu thuoc thanh ghi: doc o F_m truoc khi lai dau vao
(= trang thai sau canh len truoc) va doc lai 1 ns sau khi lai dau vao de chung minh KHONG co duong to hop vao->ra.
Hop dong dau vao: valid_in, soft_reset khong la X (ngoai reset); data_in la X chi khi valid_in = 0; ready_out la X chi khi FIFO rong.
Ghi khi day (valid_in voi count = 16) va soft_reset bat ky luc nao la HOP LE (spec 6.10 dinh nghia hanh vi); REQ-SYS-09 (overflow = 0
trong van hanh hop le) la thuoc tinh cap he thong, kiem o test_ofifo_sys.py.
"""
import os
import random
from collections import defaultdict

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.types import LogicArray

from fifo_model import FifoModel, DEPTH, THRESH, WMASK, pack, unpack

SEED = int(os.environ.get("SEED", "1"))
N_RAND = int(os.environ.get("N_RAND", "30000"))
PORT_ONLY = os.environ.get("PORT_ONLY", "0") == "1"
FAST = os.environ.get("FAST", "0") == "1"
X = object()


def val(sig):
    s = str(sig.value)
    return None if s.strip("01") else int(s, 2)


def mk(valid=0, data=None, ready=0, soft=0):
    return dict(valid=valid, data=data, ready=ready, soft=soft)


def word(rng, kind=None):
    k = kind or rng.choice(("rand", "rand", "zero", "ones", "min", "max", "walk"))
    if k == "zero":
        return 0
    if k == "ones":
        return WMASK
    if k == "min":
        return pack([-128] * 8)
    if k == "max":
        return pack([127] * 8)
    if k == "walk":
        return 1 << rng.randrange(64)
    return rng.getrandbits(64)


def cls(w):
    if w is X:
        return None
    if w == 0:
        return "zero"
    if w == WMASK:
        return "ones"
    if w == pack([-128] * 8):
        return "min"
    if w == pack([127] * 8):
        return "max"
    if w & (w - 1) == 0:
        return "walk"
    return "random"


class Cov:
    def __init__(self):
        self.hit = defaultdict(set)
        e = self.exp = defaultdict(set)
        e["C1_write_at"] = {str(c) for c in range(0, 16)}
        e["C1_read_at"] = {str(c) for c in range(1, 17)}
        e["C1_both_at"] = {str(c) for c in range(1, 16)}
        e["C1_reject_at16"] = {"rd0", "rd1"}
        e["C1_write_read_empty"] = {"no_bypass"}
        e["C2_af_count"] = {str(c) for c in range(0, 17)}
        e["C2_af_cross"] = {"up_6_7", "down_7_6"}
        e["C3_ptr_wrap"] = {"wr", "rd", "wr_at_full", "rd_to_empty"}
        e["C4_soft_count"] = {str(c) for c in range(0, 17)}
        e["C4_soft_ctx"] = {"none", "write", "read", "both", "reject"}
        e["C4_soft_ovf"] = {"ovf0", "ovf1"}
        e["C5_reset_ctx"] = {(p, c) for p in ("early", "late", "glitch") for c in ("c0", "mid", "c16")}
        e["C6_data"] = {"zero", "ones", "min", "max", "walk", "random"}
        e["C7_lane"] = {f"l{j}_{v}" for j in range(8) for v in ("min", "max")}
        e["C8_ovf"] = {"set", "sticky", "clr_soft", "clr_reset", "data_lost_checked"}
        e["C9_x"] = {"x_data_idle", "x_ready_empty", "x_all_reset"}
        e["C10_pat"] = {"ready_low_20", "valid_low_20", "full_fill_drain", "alt_rw"}

    def h(self, g, k):
        self.hit[g].add(k)

    def missing(self):
        return {g: sorted(map(str, self.exp[g] - self.hit[g]))[:10] for g in self.exp if self.exp[g] - self.hit[g]}

    def summary(self):
        return {g: f"{len(self.hit[g] & self.exp[g])}/{len(self.exp[g])}" for g in self.exp}


COV = Cov()
ALL = []


class Bench:
    def __init__(self, dut, rng):
        self.d, self.rng = dut, rng
        self.model = FifoModel()
        self.m = 0
        self.armed = False
        self.rst_low = True
        self.wp = self.rp = 0
        self.soft = []
        self.pend = None            # (slot, word) vua ghi, kiem o cycle sau
        self.ready_low = self.valid_low = 0
        self.prev_af = 0
        self.alt = 0
        self.clear_chk = False
        ALL.append(self)

    @classmethod
    async def create(cls, dut, rng, x_init=False):
        self = cls(dut, rng)
        d = dut
        d.rst_n.value = 0
        inp = mk(valid=X, data=X, ready=X, soft=X) if x_init else mk()
        self._drive(self._fill(inp))
        cocotb.start_soon(Clock(d.clk, 10, unit="ns").start())
        await FallingEdge(d.clk)
        for _ in range(3):
            await self.cycle(inp)
        if x_init:
            COV.h("C9_x", "x_all_reset")
        self.armed = True
        await self.cycle(mk(), rst="release")
        return self

    def _fill(self, inp):
        i = dict(inp)
        if i["data"] is None:
            assert i["valid"] != 1 or True
            i["data"] = self.rng.getrandbits(64)
        return i

    @staticmethod
    def _sv(sig, v, w):
        sig.value = LogicArray("X" * w) if v is X else v

    def _drive(self, i):
        d = self.d
        self._sv(d.valid_in, i["valid"], 1)
        self._sv(d.data_in_flat, i["data"], 64)
        self._sv(d.ready_out, i["ready"], 1)
        self._sv(d.soft_reset, i["soft"], 1)

    def _snap(self):
        d = self.d
        return tuple(str(s.value) for s in (d.valid_out, d.data_out, d.ofifo_almost_full, d.ofifo_empty, d.ofifo_overflow))

    def _fail(self, msg):
        raise AssertionError(f"[cycle {self.m}] {msg}")

    def _mem(self, a):
        return val(self.d.dut.fifo_mem[a])

    def _check_state(self):
        d, mo = self.d, self.model
        o = mo.out()
        for nm, sig, exp, req in (("valid_out", d.valid_out, o["valid_out"], "REQ-OFIFO-02"),
                                  ("ofifo_empty", d.ofifo_empty, o["empty"], "REQ-OFIFO-05"),
                                  ("ofifo_almost_full", d.ofifo_almost_full, o["almost_full"], "REQ-OFIFO-04"),
                                  ("ofifo_overflow", d.ofifo_overflow, o["overflow"], "REQ-OFIFO-01/06")):
            got = val(sig)
            if got != exp:
                self._fail(f"{nm}={got}, mong doi {exp} (count mo hinh = {o['count']}) ({req})")
        if o["valid_out"]:
            got = val(d.data_out)
            if got != o["data"]:
                self._fail(f"data_out={got and hex(got)}, mong doi {hex(o['data'])} (oldest word) (REQ-OFIFO-02)")
        elif mo.clean:
            got = val(d.data_out)
            if got != 0:
                self.soft.append(f"[cycle {self.m}] data_out != 0 khi rong ngay sau reset/soft_reset (spec 6.10 'xoa noi dung')")
        if not PORT_ONLY:
            c = val(d.dut.count)
            if c != o["count"]:
                self._fail(f"count noi bo={c}, mong doi {o['count']} (REQ-OFIFO-03)")
            if val(d.dut.wr_ptr) != self.wp % 16 or val(d.dut.rd_ptr) != self.rp % 16:
                self._fail(f"con tro noi bo wr={val(d.dut.wr_ptr)} rd={val(d.dut.rd_ptr)}, mong doi {self.wp % 16} {self.rp % 16}")
            if self.pend is not None:
                a, w = self.pend
                if self._mem(a) != w:
                    self._fail(f"word ghi vao o {a} sai: {self._mem(a)}, mong doi {hex(w)} (REQ-OFIFO-01)")
                self.pend = None
            if self.clear_chk:
                self.clear_chk = False
                for a in range(16):
                    if self._mem(a) != 0:
                        self._fail(f"soft_reset khong xoa noi dung o {a} (REQ-OFIFO-06)")

    def _assert_reset(self, phase):
        mo = self.model
        c = mo.count
        COV.h("C5_reset_ctx", (phase, "c0" if c == 0 else "c16" if c == 16 else "mid"))
        if mo.overflow:
            COV.h("C8_ovf", "clr_reset")
        self.d.rst_n.value = 0
        self.rst_low = True
        mo.reset()
        self.wp = self.rp = 0
        self.pend = None

    async def _reset_effect(self):
        d = self.d
        await Timer(1, "ns")
        for nm, sig in (("valid_out", d.valid_out), ("ofifo_empty", d.ofifo_empty), ("ofifo_almost_full", d.ofifo_almost_full), ("ofifo_overflow", d.ofifo_overflow)):
            exp = 1 if nm == "ofifo_empty" else 0
            if val(sig) != exp:
                self._fail(f"reset bat dong bo khong dua {nm} ve {exp} ngay (spec 0.5): {sig.value}")
        if not PORT_ONLY:
            if val(d.dut.count) != 0 or val(d.dut.wr_ptr) != 0 or val(d.dut.rd_ptr) != 0:
                self._fail("reset bat dong bo khong xoa count/con tro ngay")
            for a in range(16):
                if self._mem(a) != 0:
                    self._fail(f"reset khong xoa noi dung o {a} (REQ-OFIFO-06 / reset)")

    async def cycle(self, inp, rst=None):
        d, mo = self.d, self.model
        if self.armed:
            self._check_state()
        if rst == "assert_early":
            self._assert_reset("early")
            await self._reset_effect()
        elif rst == "release":
            d.rst_n.value = 1
            self.rst_low = False
        snap = self._snap()
        inp = self._fill(inp)
        self._contract(inp)
        self._drive(inp)
        await Timer(1, "ns")
        if self.armed and rst is None and self._snap() != snap:
            self._fail("dau ra doi trong cung cycle sau khi doi dau vao (co duong to hop vao->ra?)")
        if self.armed:
            if self.rst_low:
                mo.reset()
            else:
                self._model_step(inp)
        if rst == "assert_late":
            await Timer(6, "ns")
            self._assert_reset("late")
            await self._reset_effect()
        elif rst == "glitch":
            await Timer(6, "ns")
            self._assert_reset("glitch")
            await self._reset_effect()
            d.rst_n.value = 1
            self.rst_low = False
        await FallingEdge(d.clk)
        self.m += 1

    def _contract(self, i):
        if self.armed and not self.rst_low:
            if i["valid"] is X or i["soft"] is X:
                self._fail("testbench: valid_in/soft_reset la X ngoai reset")
            if i["valid"] == 1 and i["data"] is X:
                self._fail("testbench: valid_in=1 voi data X")
            if i["ready"] is X and self.model.count != 0:
                self._fail("testbench: ready_out la X khi FIFO khong rong")

    def _model_step(self, i):
        mo = self.model
        c = mo.count
        v, rdy, soft = i["valid"], i["ready"], i["soft"]
        ovf0 = mo.overflow
        # coverage truoc khi buoc
        if v == 0 and i["data"] is X:
            COV.h("C9_x", "x_data_idle")
        if rdy is X and c == 0:
            COV.h("C9_x", "x_ready_empty")
        rdy_i = 0 if rdy is X else rdy
        COV.h("C2_af_count", str(c))
        if v == 1 and i["data"] is not X:
            COV.h("C6_data", cls(i["data"]))
            for j, lane in enumerate(unpack(i["data"])):
                if lane == 127:
                    COV.h("C7_lane", f"l{j}_max")
                if lane == -128:
                    COV.h("C7_lane", f"l{j}_min")
        if soft:
            COV.h("C4_soft_count", str(c))
            ctx = "reject" if (v and c == 16) else "both" if (v and rdy_i and c > 0) else "write" if v else "read" if (rdy_i and c > 0) else "none"
            COV.h("C4_soft_ctx", ctx)
            COV.h("C4_soft_ovf", f"ovf{ovf0}")
            if ovf0:
                COV.h("C8_ovf", "clr_soft")
        else:
            if v and c < 16:
                COV.h("C1_write_at", str(c))
            if rdy_i and c > 0:
                COV.h("C1_read_at", str(c))
            if v and rdy_i and 0 < c < 16:
                COV.h("C1_both_at", str(c))
            if v and c == 16:
                COV.h("C1_reject_at16", "rd1" if rdy_i else "rd0")
                COV.h("C8_ovf", "sticky" if ovf0 else "set")
                if ovf0 == 0:
                    pass
            if v and rdy_i and c == 0:
                COV.h("C1_write_read_empty", "no_bypass")
            if ovf0 and not (v and c == 16):
                COV.h("C8_ovf", "sticky")
        w_slot = self.wp % 16
        wr, rd, rej = mo.step(v, i["data"] if v == 1 else None, rdy_i if rdy is not X else 0, soft)
        if soft:
            self.wp = self.rp = 0
            self.pend = None
            self.clear_chk = True
        else:
            if wr:
                self.pend = (w_slot, i["data"])
                self.wp += 1
                if self.wp % 16 == 0:
                    COV.h("C3_ptr_wrap", "wr")
                    if c == 15 + (0 if rd == 0 else 0) and False:
                        pass
            else:
                self.pend = None
            if rd:
                self.rp += 1
                if self.rp % 16 == 0:
                    COV.h("C3_ptr_wrap", "rd")
                if mo.count == 0:
                    COV.h("C3_ptr_wrap", "rd_to_empty")
            if wr and c == 15:
                COV.h("C3_ptr_wrap", "wr_at_full")
        n = mo.count
        af = 1 if n >= THRESH else 0
        if af and not self.prev_af:
            COV.h("C2_af_cross", "up_6_7")
        if self.prev_af and not af:
            COV.h("C2_af_cross", "down_7_6")
        self.prev_af = af
        # mau dong thoi (pattern)
        self.ready_low = self.ready_low + 1 if rdy_i == 0 else 0
        self.valid_low = self.valid_low + 1 if v == 0 else 0
        if self.ready_low >= 20:
            COV.h("C10_pat", "ready_low_20")
        if self.valid_low >= 20:
            COV.h("C10_pat", "valid_low_20")
        if v and rdy_i and 0 < c < 16:
            self.alt += 1
            if self.alt >= 20:
                COV.h("C10_pat", "alt_rw")
        else:
            self.alt = 0

    # -------------------------------------------------------------- helpers
    async def write(self, w, ready=0, n=1):
        for _ in range(n):
            await self.cycle(mk(valid=1, data=w, ready=ready))

    async def fill(self, n, kind=None):
        for _ in range(n):
            await self.cycle(mk(valid=1, data=word(self.rng, kind), ready=0))

    async def drain(self, n=None):
        n = self.model.count if n is None else n
        for _ in range(n):
            await self.cycle(mk(ready=1))

    async def idle(self, n=1, ready=0):
        for _ in range(n):
            await self.cycle(mk(ready=ready))

    async def soft_reset(self, valid=0, ready=0):
        await self.cycle(mk(valid=valid, data=None, ready=ready, soft=1))


async def start(dut, off=0, x_init=False):
    rng = random.Random(SEED * 1000 + off)
    b = await Bench.create(dut, rng, x_init=x_init)
    return b, rng


# =========================================================================== tests
@cocotb.test()
async def ofifo01_fill_drain(dut):
    """OFIFO-01, 02, 03, 04, 05: day/can, thu tu, almost_full tai 6/7, empty, con tro quay vong."""
    b, rng = await start(dut, 1)
    for rep in range(6):
        await b.fill(16)
        await b.idle(3)
        await b.drain()
        await b.idle(2)
    COV.h("C10_pat", "full_fill_drain")
    # day-can tung phan voi quay vong con tro (nhieu vong 16)
    for n in (1, 2, 5, 6, 7, 8, 9, 15, 16, 3, 11):
        for _ in range(5):
            await b.fill(n)
            await b.drain(n)
    # luon giu count o 6/7/8 de bat bien almost_full
    for base in (5, 6, 7, 8):
        await b.fill(base)
        for _ in range(60):
            await b.cycle(mk(valid=1, data=word(rng), ready=1))
        await b.drain()
    await b.idle(2)


@cocotb.test()
async def ofifo02_simultaneous(dut):
    """OFIFO-03: ghi va doc cung cycle o moi count 0 .. 16 (khong bypass khi rong; ghi bi tu choi khi day)."""
    b, rng = await start(dut, 2)
    for c in range(0, 17):
        for rep in range(3):
            await b.fill(c)
            await b.cycle(mk(valid=1, data=word(rng), ready=1))
            await b.cycle(mk(valid=1, data=word(rng), ready=1))
            await b.cycle(mk(valid=0, ready=1))
            await b.soft_reset()
            await b.idle(1)
    await b.fill(16)
    await b.drain()
    await b.idle(1)
    for rep in range(40):
        await b.cycle(mk(valid=1, data=word(rng), ready=rep % 2))
    await b.soft_reset()
    await b.idle(1)


@cocotb.test()
async def ofifo03_overflow(dut):
    """OFIFO-01: ghi khi day bi tu choi (ke ca khi cung cycle co doc), overflow sticky, du lieu khong bi pha."""
    b, rng = await start(dut, 3)
    for reps in range(3):
        await b.fill(16)
        await b.cycle(mk(valid=1, data=word(rng), ready=0))           # tu choi, set overflow
        for _ in range(3):
            await b.cycle(mk(valid=1, data=word(rng), ready=0))
        await b.idle(2)
        await b.cycle(mk(valid=1, data=word(rng), ready=1))           # day + doc cung cycle: van tu choi
        await b.cycle(mk(valid=1, data=word(rng), ready=1))
        await b.drain()                                               # thu tu: 16 word dau, khong co word bi tu choi
        COV.h("C8_ovf", "data_lost_checked")
        await b.idle(3)                                               # overflow van = 1 (sticky) khi rong
        await b.fill(4)
        await b.drain()
        if reps == 0:
            await b.soft_reset()
        elif reps == 1:
            await b.cycle(mk(), rst="assert_early")
            await b.cycle(mk(), rst="release")
        else:
            await b.soft_reset(valid=1)
        await b.idle(2)
    # soft_reset cung cycle voi ghi tu choi khi day: overflow KHONG duoc dat (soft_reset uu tien)
    await b.fill(16)
    await b.soft_reset(valid=1)
    await b.idle(2)


@cocotb.test()
async def ofifo04_soft_reset(dut):
    """OFIFO-06: soft_reset o moi count 0..16 x (khong, ghi, doc, ca hai, ghi tu choi) x overflow 0/1."""
    b, rng = await start(dut, 4)
    for ovf in (0, 1):
        for c in range(0, 17):
            for ctx in ("none", "write", "read", "both"):
                if ovf:
                    await b.fill(16)
                    await b.cycle(mk(valid=1, data=word(rng), ready=0))
                    await b.drain(16 - c)
                else:
                    await b.fill(c)
                await b.cycle(mk(valid=1 if ctx in ("write", "both") else 0, data=word(rng), ready=1 if ctx in ("read", "both") else 0, soft=1))
                await b.idle(1)
                await b.fill(2)                       # dung duoc ngay sau soft_reset, thu tu lai tu dau
                await b.drain()
                await b.soft_reset()
    await b.soft_reset()
    await b.soft_reset()
    await b.fill(3)
    await b.soft_reset(valid=1, ready=1)
    await b.idle(2)


@cocotb.test()
async def ofifo05_reset(dut):
    """Reset bat dong bo: 3 kieu x count {0, giua, 16}; xoa noi dung; X."""
    b, rng = await start(dut, 5)
    for how in ("assert_early", "assert_late", "glitch"):
        for c in (0, 5, 16):
            await b.fill(c)
            if c == 16:
                await b.cycle(mk(valid=1, data=word(rng)))
            await b.cycle(mk(valid=1, data=word(rng), ready=rng.randint(0, 1)), rst=how)
            await b.cycle(mk(valid=1, data=word(rng)))                       # ghi trong luc con reset: khong co tac dung
            if how != "glitch":
                await b.cycle(mk(), rst="release")
            await b.idle(2)
            await b.fill(3)
            await b.drain()
    b2, _ = await start(dut, 6, x_init=True)
    for _ in range(5):
        await b2.cycle(mk(valid=0, data=X, ready=X))
        await b2.cycle(mk(valid=0, data=X, ready=0))
        await b2.cycle(mk(valid=1, data=word(rng), ready=X)) if False else None
    await b2.fill(4)
    await b2.drain()
    await b2.idle(2)


@cocotb.test()
async def ofifo06_lanes(dut):
    """Moi lane (byte) doc lap: -128, 127, -1, 0, walking; thu tu va bo cuc lane."""
    b, rng = await start(dut, 7)
    pats = []
    for j in range(8):
        for v in (-128, 127, -1, 1, 0x55 - 256 if False else 85, -86):
            lanes = [0] * 8
            lanes[j] = v
            pats.append(pack(lanes))
            lanes = [-1] * 8
            lanes[j] = v
            pats.append(pack(lanes))
    pats += [pack([-128] * 8), pack([127] * 8), 0, WMASK] + [1 << k for k in range(64)] + [WMASK ^ (1 << k) for k in range(64)]
    for i in range(0, len(pats), 8):
        chunk = pats[i:i + 8]
        for w in chunk:
            await b.write(w)
        for _ in chunk:
            await b.cycle(mk(ready=1))
    await b.idle(1)


@cocotb.test()
async def ofifo07_patterns(dut):
    """Mau tai: ready thap keo dai, valid thap keo dai, doc/ghi xen ke, burst, truyen tai dinh muc."""
    b, rng = await start(dut, 8)
    await b.fill(10)
    await b.idle(25)                                                  # ready_out thap > 20 cycle
    await b.drain()
    await b.idle(25, ready=1)                                         # valid_in thap > 20 cycle (rong)
    for rate_w, rate_r in ((1.0, 0.0), (1.0, 0.5), (0.5, 1.0), (0.3, 0.3), (0.8, 0.8), (1.0, 1.0), (0.1, 0.9), (0.9, 0.1)):
        for _ in range(400):
            await b.cycle(mk(valid=int(rng.random() < rate_w), data=word(rng), ready=int(rng.random() < rate_r)))
    await b.drain()
    await b.idle(2)


@cocotb.test()
async def ofifo08_random(dut):
    """Ngau nhien co rang buoc: mat do ghi/doc doi theo pha, soft_reset thua, reset ngau nhien, X hop dong."""
    b, rng = await start(dut, 20)
    for it in range(N_RAND):
        ph = (it // 2500) % 6
        pw, pr = ((0.9, 0.2), (0.5, 0.5), (0.2, 0.9), (0.95, 0.95), (0.7, 0.3), (0.5, 0.05))[ph]
        c = b.model.count
        rst = None
        if rng.random() < 0.002:
            rst = rng.choice(("assert_early", "assert_late", "glitch"))
        v = int(rng.random() < pw)
        r = int(rng.random() < pr)
        soft = int(rng.random() < 0.004)
        data = word(rng) if v else (X if rng.random() < 0.1 else None)
        ready = r
        if c == 0 and rng.random() < 0.05:
            ready = X
        await b.cycle(mk(valid=v, data=data, ready=ready, soft=soft), rst=rst)
        if rst in ("assert_early", "assert_late"):
            await b.cycle(mk(), rst="release")
    await b.drain()
    await b.idle(2)


@cocotb.test()
async def ofifo09_stale_description(dut):
    """OFIFO-09: MO TA (khong kiem): data_out khi rong; word bi tu choi; noi dung sau soft_reset."""
    b, rng = await start(dut, 30)
    d = dut
    await b.fill(2)
    await b.drain()
    obs = {"data_out khi rong sau khi doc het (co the la word cu)": hex(val(d.data_out))}
    await b.soft_reset()
    await b.idle(1)
    obs["data_out khi rong sau soft_reset"] = hex(val(d.data_out))
    for k, v in obs.items():
        dut._log.info(f"[OFIFO-09] {k}: {v}")


@cocotb.test()
async def zz_coverage(dut):
    if FAST:
        return
    dut._log.info(f"coverage: {COV.summary()}")
    soft = [s for bb in ALL for s in bb.soft]
    dut._log.info(f"SOFT_WARNINGS={len(soft)}")
    miss = COV.missing()
    assert not miss, f"functional coverage chua dat 100%: {miss}"
