"""cocotb testbench cho cfg_reg_block v4.0 (Icarus, 4 trang thai).

Quy uoc thoi gian: cycle m bat dau o canh XUONG F_m. Dau vao cycle m duoc lai o F_m, DUT lay mau o canh len (F_m + 5ns).
Dau ra chi phu thuoc thanh ghi (cfg_*, cfg_error, gia tri dan xuat, done) doc o F_m truoc khi lai dau vao
(= trang thai sau canh len truoc); dau ra to hop (frame_start, soft_reset, rdata) doc 1 ns sau khi lai dau vao.
Hop dong dau vao (test chinh): khong ghi thanh ghi cau hinh va khong ghi START khi busy_in = 1 (REQ-SYS-05, 06);
wen = 0 thi addr/wdata la rac (ke ca X); ren = 0 thi addr la rac (ke ca X); khong cung luc busy/done mau thuan khong yeu cau.
Cac truong hop ngoai hop dong chi duoc MO TA o CFG-13 (khong phai yeu cau).
"""
import os
import random
from collections import defaultdict

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.types import LogicArray

from cfg_model import *

SEED = int(os.environ.get("SEED", "1"))
N_RAND = int(os.environ.get("N_RAND", "30000"))
PORT_ONLY = os.environ.get("PORT_ONLY", "0") == "1"
FAST = os.environ.get("FAST", "0") == "1"
X = object()

RAWP = [("cfg_kernel_size", "kernel_size"), ("cfg_stride", "stride"), ("cfg_pad_mode", "pad_mode"),
        ("cfg_in_channels", "in_channels"), ("cfg_out_channels", "out_channels"), ("cfg_in_height", "in_height"),
        ("cfg_in_width", "in_width"), ("cfg_requant_shift", "requant_shift"), ("cfg_relu_bypass", "relu_bypass"),
        ("cfg_skip_en", "skip_en"), ("cfg_skip_shift", "skip_shift")]
DERP = [("cfg_out_h", "out_h"), ("cfg_out_w", "out_w"), ("cfg_pad_top", "pad_top"), ("cfg_pad_left", "pad_left"),
        ("cfg_num_cin_tiles", "nci"), ("cfg_num_cout_tiles", "nco")]
STATE_SIGS = [p for p, _ in RAWP] + [p for p, _ in DERP] + ["cfg_error"]
ADDR_NAME = {CTRL: "CTRL", STATUS: "STATUS", CFG0: "CFG0", CFG1: "CFG1", CFG2: "CFG2", REQ: "REQ", POST: "POST"}


def val(sig):
    s = str(sig.value)
    return None if s.strip("01") else int(s, 2)


def aclass(a):
    if a in ADDR_NAME:
        return ADDR_NAME[a]
    return "unmapped_lo" if a < 0x1C else "unmapped_hi"


def mk(wen=0, addr=None, wdata=None, ren=0, busy=0, done_in=0):
    return dict(wen=wen, addr=addr, wdata=wdata, ren=ren, busy=busy, done_in=done_in)


class Cov:
    def __init__(self):
        self.hit = defaultdict(set)
        e = self.exp = defaultdict(set)
        for c in list(ADDR_NAME.values()) + ["unmapped_lo", "unmapped_hi"]:
            e["C1_write_addr"].add(c)
            e["C1_read_addr"].add(c)
        e["C2_error_cause"] = {"K", "stride", "inch0", "inch65", "outch0", "outch65", "inh0", "inh257", "inw0", "inw257", "skip_shift"}
        e["C3_K"] = {str(k) for k in range(8)}
        e["C3_stride"] = {str(k) for k in range(4)}
        e["C3_pad"] = {"0", "1"}
        e["C4_valid_combo"] = {f"K{k}s{s}p{p}" for k in (1, 3, 5) for s in (1, 2) for p in (0, 1)}
        for dim in ("h", "w"):
            e["C5_in_" + dim] = {"1", "2", "3-7", "8-31", "32-127", "128-255", "256"}
        e["C6_nci"] = {str(k) for k in range(1, 9)}
        e["C6_nco"] = {str(k) for k in range(1, 9)}
        e["C7_start"] = {"fired", "blocked_error", "wdata0_zero", "not_ctrl", "wen0"}
        e["C7_soft"] = {"fired", "blocked_busy", "wdata1_zero", "fired_in_error"}
        e["C8_done"] = {"set", "hold", "cleared_by_start", "start_error_keeps", "done_and_start_prio", "done_in_repeat"}
        e["C9_status"] = {f"b{b}d{d}e{r}" for b in (0, 1) for d in (0, 1) for r in (0, 1)}
        e["C10_reset_ctx"] = {(p, d) for p in ("early", "late", "glitch") for d in ("done0", "done1")}
        e["C11_x"] = {"x_bus_idle", "x_all_reset", "x_wdata_nowrite"}
        e["C12_resnet"] = {f"run{i}" for i in range(1, 10)}
        e["C13_skip"] = {f"en{en}_{b}" for en in (0, 1) for b in ("0", "1-22", "23", "24", "25-31")}
        e["C14_wen_ren"] = {"same_cycle"}
        e["C15_unused_bits"] = {"CFG0", "CFG1", "CFG2", "REQ", "POST"}

    def h(self, g, k):
        self.hit[g].add(k)

    def missing(self):
        return {g: sorted(map(str, self.exp[g] - self.hit[g]))[:10] for g in self.exp if self.exp[g] - self.hit[g]}

    def summary(self):
        return {g: f"{len(self.hit[g] & self.exp[g])}/{len(self.exp[g])}" for g in self.exp}


COV = Cov()
ALL = []


def dbin(n):
    return "1" if n == 1 else "2" if n == 2 else "3-7" if n < 8 else "8-31" if n < 32 else "32-127" if n < 128 else \
        "128-255" if n < 256 else "256" if n == 256 else None


def sbin(s):
    return "0" if s == 0 else "1-22" if s < 23 else "23" if s == 23 else "24" if s == 24 else "25-31"


class Bench:
    def __init__(self, dut, rng):
        self.d, self.rng = dut, rng
        self.model = CfgModel()
        self.m = 0
        self.armed = False
        self.checks = True
        self.contract = True
        self.rst_low = True
        self.n_cycles = 0
        self.last = None
        ALL.append(self)

    @classmethod
    async def create(cls, dut, rng, x_init=False):
        self = cls(dut, rng)
        d = dut
        d.rst_n.value = 0
        inp = mk(wen=X, addr=X, wdata=X, ren=X, busy=X, done_in=X) if x_init else mk()
        self._drive(self._fill(inp))
        cocotb.start_soon(Clock(d.clk, 10, unit="ns").start())
        await FallingEdge(d.clk)
        for _ in range(3):
            await self.cycle(inp)
        if x_init:
            COV.h("C11_x", "x_all_reset")
        self.armed = True
        await self.cycle(mk(), rst="release")
        return self

    # ---------------------------------------------------------------- dut I/O
    def _fill(self, inp):
        i = dict(inp)
        if i["addr"] is None:
            i["addr"] = self.rng.randrange(256)
        if i["wdata"] is None:
            i["wdata"] = self.rng.getrandbits(32)
        return i

    @staticmethod
    def _sv(sig, v, w):
        sig.value = LogicArray("X" * w) if v is X else v

    def _drive(self, i):
        d = self.d
        self._sv(d.wen, i["wen"], 1)
        self._sv(d.ren, i["ren"], 1)
        self._sv(d.addr, i["addr"], 8)
        self._sv(d.wdata, i["wdata"], 32)
        self._sv(d.busy_in, i["busy"], 1)
        self._sv(d.done_in, i["done_in"], 1)

    def _snap(self):
        d = self.d
        s = tuple(str(getattr(d, p).value) for p in STATE_SIGS)
        return s if PORT_ONLY else s + (str(d.done.value),)

    def _fail(self, msg):
        raise AssertionError(f"[cycle {self.m}] {msg}")

    # ---------------------------------------------------------------- checks
    def _check_state(self):
        d, mo = self.d, self.model
        r = mo.raw()
        for p, k in RAWP:
            got = val(getattr(d, p))
            if got != r[k]:
                self._fail(f"{p}={got}, mong doi {r[k]} (REQ-CFG-01/02/09)")
        e = val(d.cfg_error)
        if e != mo.error():
            self._fail(f"cfg_error={e}, mong doi {mo.error()} (REQ-CFG-06): {mo.raw()}")
        dd = mo.derived()
        for p, k in DERP:
            exp = dd[k]
            if exp is None:
                continue
            got = val(getattr(d, p))
            if got != exp:
                self._fail(f"{p}={got}, mong doi {exp} (REQ-CFG-07): K={mo.K} s={mo.stride} pad={mo.pad} "
                           f"in={mo.inh}x{mo.inw} ch={mo.inch}->{mo.outch}")
        if not PORT_ONLY:
            g = val(d.done)
            if g != mo.done:
                self._fail(f"DONE={g}, mong doi {mo.done} (REQ-CFG-05)")

    def _check_comb(self, inp):
        d, mo = self.d, self.model
        exp = mo.comb(inp)
        for p in ("frame_start", "soft_reset", "rdata"):
            got = val(getattr(d, p))
            if got != exp[p]:
                req = {"frame_start": "REQ-CFG-03", "soft_reset": "REQ-CFG-04", "rdata": "REQ-CFG-05/08/09"}[p]
                self._fail(f"{p}={got}, mong doi {exp[p]} ({req}): wen={inp['wen']} ren={inp['ren']} addr={inp['addr']} "
                           f"wdata={inp['wdata']} busy={inp['busy']} err={mo.error()}")

    def _assert_reset(self, phase):
        mo = self.model
        COV.h("C10_reset_ctx", (phase, "done1" if mo.done else "done0"))
        self.d.rst_n.value = 0
        self.rst_low = True
        mo.reset()

    async def _reset_effect(self):
        d = self.d
        await Timer(1, "ns")
        for p, _ in RAWP + DERP[4:]:
            if val(getattr(d, p)) is None:
                self._fail(f"reset bat dong bo khong xoa {p}: {getattr(d, p).value}")
        for p, _ in RAWP:
            if val(getattr(d, p)) != 0:
                self._fail(f"reset bat dong bo khong dua {p} ve 0 ngay (REQ-CFG-01)")
        if val(d.cfg_error) != 1:
            self._fail("sau reset cfg_error phai bang 1 (REQ-CFG-01)")
        if not PORT_ONLY and val(d.done) != 0:
            self._fail("reset bat dong bo khong xoa DONE ngay")

    # ---------------------------------------------------------------- cycle
    async def cycle(self, inp, rst=None):
        d, mo = self.d, self.model
        if self.armed and self.checks:
            self._check_state()
        if rst == "assert_early":
            self._assert_reset("early")
            await self._reset_effect()
        elif rst == "release":
            d.rst_n.value = 1
            self.rst_low = False
        snap = self._snap()
        inp = self._fill(inp)
        self._drive(inp)
        self.n_cycles += 1
        await Timer(1, "ns")
        if self.armed and self.checks:
            if self.contract and not self.rst_low:
                self._contract(inp)
            self._check_comb(inp)
            self._cov(inp)
            if rst is None and self._snap() != snap:
                self._fail("thanh ghi / dau ra khong qua flop doi trong cung cycle sau khi doi dau vao (co duong to hop vao thanh ghi?)")
        if self.armed:
            if self.rst_low:
                mo.reset()
            elif self.checks:
                mo.step(inp)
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
        if i["wen"] == 1 and i["busy"] == 1:
            a, w = i["addr"], i["wdata"]
            if a in (CFG0, CFG1, CFG2, REQ, POST):
                self._fail("testbench: ghi thanh ghi cau hinh khi busy_in=1 (ngoai hop dong, REQ-SYS-06)")
            if a == CTRL and (w & 1):
                self._fail("testbench: ghi START khi busy_in=1 (ngoai hop dong, REQ-SYS-05)")
        for k in ("wen", "ren", "busy", "done_in"):
            if i[k] is X:
                self._fail(f"testbench: {k} la X ngoai reset")
        if i["wen"] == 1 and (i["addr"] is X or i["wdata"] is X):
            self._fail("testbench: wen=1 voi addr/wdata la X")
        if i["ren"] == 1 and i["addr"] is X:
            self._fail("testbench: ren=1 voi addr la X")

    def _cov(self, i):
        mo = self.model
        wen, ren, a, w, busy = i["wen"], i["ren"], i["addr"], i["wdata"], i["busy"]
        e = mo.error()
        if wen == 1 and not self.rst_low:
            COV.h("C1_write_addr", aclass(a))
        if ren == 1:
            COV.h("C1_read_addr", aclass(a))
        if wen == 1 and ren == 1:
            COV.h("C14_wen_ren", "same_cycle")
        if wen == 0 and ren == 0 and (a is X or w is X):
            COV.h("C11_x", "x_bus_idle")
        if wen == 0 and w is X:
            COV.h("C11_x", "x_wdata_nowrite")
        if self.rst_low:
            return
        # C7
        if wen == 0:
            COV.h("C7_start", "wen0")
        elif a != CTRL:
            COV.h("C7_start", "not_ctrl")
        elif not (w & 1):
            COV.h("C7_start", "wdata0_zero")
        elif e:
            COV.h("C7_start", "blocked_error")
        else:
            COV.h("C7_start", "fired")
        if wen == 1 and a == CTRL and (w & 2):
            COV.h("C7_soft", "blocked_busy" if busy else "fired")
            if not busy and e:
                COV.h("C7_soft", "fired_in_error")
        if wen == 1 and a == CTRL and not (w & 2):
            COV.h("C7_soft", "wdata1_zero")
        # C8
        fs = mo.comb(i)["frame_start"]
        if i["done_in"] == 1 and fs == 1:
            COV.h("C8_done", "done_and_start_prio")
        elif fs == 1 and mo.done == 1:
            COV.h("C8_done", "cleared_by_start")
        elif wen == 1 and a == CTRL and (w & 1) and e and mo.done == 1:
            COV.h("C8_done", "start_error_keeps")
        elif i["done_in"] == 1 and mo.done == 0:
            COV.h("C8_done", "set")
        elif i["done_in"] == 1 and mo.done == 1:
            COV.h("C8_done", "done_in_repeat")
        elif mo.done == 1:
            COV.h("C8_done", "hold")
        if ren == 1 and a == STATUS:
            COV.h("C9_status", f"b{busy}d{mo.done}e{e}")
        # config coverage (valid state)
        COV.h("C3_K", str(mo.K))
        COV.h("C3_stride", str(mo.stride))
        COV.h("C3_pad", str(mo.pad))
        if e == 0:
            COV.h("C4_valid_combo", f"K{mo.K}s{mo.stride}p{mo.pad}")
            COV.h("C5_in_h", dbin(mo.inh))
            COV.h("C5_in_w", dbin(mo.inw))
            COV.h("C6_nci", str(ceil_div(mo.inch, 8)))
            COV.h("C6_nco", str(ceil_div(mo.outch, 8)))
        COV.h("C13_skip", f"en{mo.skip_en}_{sbin(mo.skip_shift)}")
        # nguyen nhan loi duy nhat
        causes = []
        if mo.K not in (1, 3, 5): causes.append("K")
        if mo.stride not in (1, 2): causes.append("stride")
        if mo.inch == 0: causes.append("inch0")
        if mo.inch > 64: causes.append("inch65")
        if mo.outch == 0: causes.append("outch0")
        if mo.outch > 64: causes.append("outch65")
        if mo.inh == 0: causes.append("inh0")
        if mo.inh > 256: causes.append("inh257")
        if mo.inw == 0: causes.append("inw0")
        if mo.inw > 256: causes.append("inw257")
        if mo.skip_en and mo.skip_shift > 23: causes.append("skip_shift")
        if len(causes) == 1:
            COV.h("C2_error_cause", causes[0])
        # bit khong dung (ghi 1 vao bit khong dung cua thanh ghi co the ghi)
        if wen == 1 and a in (CFG0, CFG1, CFG2, REQ, POST):
            unused = {CFG0: 0xFFFFFFC0, CFG1: 0xFFFF0000, CFG2: 0xFFF00000, REQ: 0xFFFFFFE0, POST: 0xFFFFFF80}[a]
            if w & unused:
                COV.h("C15_unused_bits", ADDR_NAME[a])

    # ---------------------------------------------------------------- helpers
    async def idle(self, n=1, busy=0, garbage=True):
        for _ in range(n):
            await self.cycle(mk(busy=busy) if not garbage else mk(busy=busy, wdata=None))

    async def wr(self, a, w, busy=0, ren=0, done_in=0, raddr=None):
        await self.cycle(mk(wen=1, addr=a, wdata=w, busy=busy, ren=ren, done_in=done_in))

    async def rd(self, a, busy=0, done_in=0):
        await self.cycle(mk(ren=1, addr=a, busy=busy, done_in=done_in))

    async def prog(self, K=3, stride=1, pad=1, inch=8, outch=8, inh=8, inw=8, rq=0, relu=0, skip_en=0, ss=0, junk=False):
        r = self.rng
        j = (lambda m: r.getrandbits(32) & m) if junk else (lambda m: 0)
        await self.wr(CFG0, w_cfg0(K, stride, pad) | j(0xFFFFFFC0))
        await self.wr(CFG1, w_cfg1(inch, outch) | j(0xFFFF0000))
        await self.wr(CFG2, w_cfg2(inh, inw) | j(0xFFF00000))
        await self.wr(REQ, rq | j(0xFFFFFFE0))
        await self.wr(POST, w_post(relu, skip_en, ss) | j(0xFFFFFF80))

    async def reset(self, how="assert_early", n=2):
        await self.cycle(mk(), rst=how)
        for _ in range(n - 1):
            await self.cycle(mk())
        await self.cycle(mk(), rst="release")


def rand_valid(rng):
    return dict(K=rng.choice((1, 3, 5)), stride=rng.choice((1, 2)), pad=rng.randint(0, 1),
                inch=rng.randint(1, 64), outch=rng.randint(1, 64), inh=rng.randint(1, 256), inw=rng.randint(1, 256),
                rq=rng.randrange(32), relu=rng.randint(0, 1), skip_en=rng.randint(0, 1), ss=rng.randint(0, 23))


async def start(dut, seed_off=0, x_init=False):
    rng = random.Random(SEED * 1000 + seed_off)
    b = await Bench.create(dut, rng, x_init=x_init)
    return b, rng


# =========================================================================== tests
@cocotb.test()
async def cfg01_reset_values(dut):
    """CFG-01: sau reset moi truong = 0, cfg_error = 1, doc moi dia chi."""
    b, rng = await start(dut, 1)
    for a in range(0, 0x20, 4):
        await b.rd(a)
    await b.rd(STATUS, busy=1)
    await b.prog(**rand_valid(rng))
    for a in ADDRS:
        await b.rd(a)
    await b.reset("assert_early")
    for a in ADDRS:
        await b.rd(a)
    await b.idle(3)


@cocotb.test()
async def cfg02_registers(dut):
    """CFG-02, 15: ghi/doc tung thanh ghi, bit khong dung, dia chi la, wen=0."""
    b, rng = await start(dut, 2)
    pats = [0xFFFFFFFF, 0, 0xAAAAAAAA, 0x55555555] + [1 << k for k in range(32)] + [0xFFFFFFFF ^ (1 << k) for k in range(32)]
    for a in (CFG0, CFG1, CFG2, REQ, POST):
        for p in pats:
            await b.wr(a, p)
            await b.rd(a)
        for _ in range(60):
            await b.wr(a, rng.getrandbits(32))
            await b.rd(a)
    # moi dia chi 0..255 voi 4 kieu du lieu: dia chi la khong doi trang thai, dia chi anh xa chi doi truong cua no
    for a in range(256):
        for p in (0xFFFFFFFF, 0xAAAAAAAA, 0x55555555, None):
            if a not in (CFG0, CFG1, CFG2, REQ, POST, CTRL):
                await b.prog(**rand_valid(rng), junk=True)
            await b.wr(a, p if p is not None else rng.getrandbits(32) & 0xFFFFFFFC)   # tranh START/SOFT_RESET o CTRL
            await b.rd(a)
    # wen = 0 voi dia chi anh xa + du lieu rac: khong doi gi
    await b.prog(**rand_valid(rng))
    for _ in range(300):
        await b.cycle(mk(wen=0, addr=rng.choice(ADDRS + (rng.randrange(256),)), wdata=None))
    # ghi lien tiep moi cycle, khac dia chi
    for _ in range(400):
        await b.wr(rng.choice((CFG0, CFG1, CFG2, REQ, POST)), rng.getrandbits(32))
    await b.idle(2)


@cocotb.test()
async def cfg03_start_soft_reset(dut):
    """CFG-03, 04: frame_start / soft_reset to hop, vet can voi wen, addr, wdata, cfg_error, busy_in."""
    b, rng = await start(dut, 3)
    bad = [dict(K=0), dict(K=2), dict(K=4), dict(K=7), dict(stride=0), dict(stride=3), dict(inch=0), dict(inch=65),
           dict(outch=0), dict(outch=65), dict(inh=0), dict(inh=257), dict(inw=0), dict(inw=257), dict(skip_en=1, ss=24),
           dict(skip_en=1, ss=31)]
    for variant in [{}] + bad:
        cfg = rand_valid(rng)
        cfg.update(variant)
        await b.prog(**cfg)
        for busy in (0, 1):
            for wen in (0, 1):
                for a in range(256):
                    for lo in (0, 1, 2, 3):
                        if wen == 1 and a == CTRL and (lo & 1) and busy == 1:
                            continue                       # ngoai hop dong (REQ-SYS-05)
                        if wen == 1 and a in (CFG0, CFG1, CFG2, REQ, POST):
                            continue                       # khong doi cau hinh trong vet can nay
                        if a not in (CTRL,) and (a % 3) and lo in (1, 2) and not variant:
                            continue                       # giam so luong o dia chi khac CTRL
                        await b.cycle(mk(wen=wen, addr=a, wdata=(rng.getrandbits(30) << 2) | lo, busy=busy,
                                         ren=rng.randint(0, 1)))
    # soft_reset khong bi chan boi cfg_error (sau reset cfg_error = 1)
    await b.reset("assert_early")
    for busy in (0, 1):
        await b.cycle(mk(wen=1, addr=CTRL, wdata=2, busy=busy))
        await b.cycle(mk(wen=1, addr=CTRL, wdata=3 if busy == 0 else 2, busy=busy))
    await b.idle(2)


@cocotb.test()
async def cfg04_status_done(dut):
    """CFG-05: STATUS = {ERROR, DONE, BUSY}; DONE set boi done_in, giu, xoa boi frame_start (uu tien)."""
    b, rng = await start(dut, 4)
    await b.prog(**rand_valid(rng))
    for _ in range(3):
        await b.rd(STATUS)
    await b.rd(STATUS, done_in=1)                      # set
    for _ in range(4):
        await b.rd(STATUS)                             # giu
    await b.cycle(mk(ren=1, addr=STATUS, done_in=1))   # done_in lap lai
    await b.wr(STATUS, 0xFFFFFFFF)                     # ghi STATUS bi bo qua
    await b.wr(CTRL, 2)                                # soft_reset khong xoa DONE
    await b.rd(STATUS)
    await b.wr(CTRL, 1, ren=1)                         # START hop le: xoa DONE
    await b.rd(STATUS)
    await b.wr(CTRL, 1, done_in=1)                     # START cung cycle done_in: uu tien frame_start => DONE = 0 sau do
    await b.rd(STATUS)
    await b.cycle(mk(done_in=1, ren=1, addr=STATUS))
    await b.wr(CTRL, 1, done_in=1)                     # done_in giu 2 cycle: cycle sau dat lai
    await b.cycle(mk(ren=1, addr=STATUS, done_in=1))
    await b.rd(STATUS)
    # START khi cfg_error = 1 khong xoa DONE
    await b.wr(CFG0, w_cfg0(2, 1, 1))
    await b.cycle(mk(done_in=1))
    await b.wr(CTRL, 1)
    await b.rd(STATUS)
    for busy in (0, 1, 0, 1):
        await b.rd(STATUS, busy=busy)
    # ngau nhien
    for _ in range(1500):
        k = rng.random()
        cfgerr = b.model.error()
        busy = rng.randint(0, 1)
        if k < 0.3:
            await b.cycle(mk(ren=1, addr=STATUS, busy=busy, done_in=int(rng.random() < 0.3)))
        elif k < 0.55:
            await b.cycle(mk(wen=1, addr=CTRL, wdata=(rng.getrandbits(30) << 2) | rng.choice((0, 2, 3 if busy == 0 else 2)),
                             busy=busy, done_in=int(rng.random() < 0.3)))
        elif k < 0.7 and busy == 0:
            await b.prog(**rand_valid(rng))
        elif k < 0.8 and busy == 0:
            await b.wr(CFG0, rng.getrandbits(6))
        else:
            await b.cycle(mk(busy=busy, done_in=int(rng.random() < 0.3), wdata=None))
    await b.idle(2)


@cocotb.test()
async def cfg05_error(dut):
    """CFG-06: cfg_error theo dung 11 dieu kien, quet toan dai tung truong."""
    b, rng = await start(dut, 5)
    base = dict(K=3, stride=1, pad=1, inch=8, outch=8, inh=8, inw=8, rq=0, relu=0, skip_en=0, ss=0)
    await b.prog(**base)
    await b.rd(STATUS)
    for pad in (0, 1):
        for K in range(8):
            for s in range(4):
                await b.wr(CFG0, w_cfg0(K, s, pad))
    await b.wr(CFG0, w_cfg0(3, 1, 1))
    for i in range(256):
        await b.wr(CFG1, w_cfg1(i, 8))
    for i in range(256):
        await b.wr(CFG1, w_cfg1(8, i))
    await b.wr(CFG1, w_cfg1(8, 8))
    for i in range(1024):
        await b.wr(CFG2, w_cfg2(i, 8))
    for i in range(1024):
        await b.wr(CFG2, w_cfg2(8, i))
    await b.wr(CFG2, w_cfg2(8, 8))
    for en in (0, 1):
        for ss in range(32):
            await b.wr(POST, w_post(rng.randint(0, 1), en, ss))
            await b.rd(STATUS)
    await b.wr(POST, 0)
    # cap bien cua tung truong
    for (a, mk_w, lst) in ((CFG1, lambda v: w_cfg1(v, 8), (0, 1, 64, 65, 255)), (CFG1, lambda v: w_cfg1(8, v), (0, 1, 64, 65, 255)),
                           (CFG2, lambda v: w_cfg2(v, 8), (0, 1, 256, 257, 1023, 512)), (CFG2, lambda v: w_cfg2(8, v), (0, 1, 256, 257, 1023, 512))):
        for v in lst:
            await b.wr(a, mk_w(v))
            await b.rd(STATUS)
        await b.wr(a, w_cfg1(8, 8) if a == CFG1 else w_cfg2(8, 8))
    # to hop ngau nhien co trong so: moi truong o {hop le, bien, sai}
    pick = lambda ok, edge, bad: rng.choice([ok] * 6 + edge * 2 + bad)
    for _ in range(1500):
        c = dict(K=pick(rng.choice((1, 3, 5)), [1, 5], [0, 2, 4, 6, 7]), stride=pick(rng.choice((1, 2)), [1, 2], [0, 3]),
                 pad=rng.randint(0, 1), inch=pick(rng.randint(1, 64), [1, 64], [0, 65, 128, 255]),
                 outch=pick(rng.randint(1, 64), [1, 64], [0, 65, 128, 255]), inh=pick(rng.randint(1, 256), [1, 256], [0, 257, 512, 1023]),
                 inw=pick(rng.randint(1, 256), [1, 256], [0, 257, 512, 1023]), rq=rng.randrange(32), relu=rng.randint(0, 1),
                 skip_en=rng.randint(0, 1), ss=pick(rng.randint(0, 23), [23], [24, 25, 31]))
        await b.prog(**c, junk=True)
        await b.rd(STATUS, busy=rng.randint(0, 1))
        await b.wr(CTRL, 1 | rng.choice((0, 2)))                       # START: chi phat khi hop le
    await b.idle(2)


@cocotb.test()
async def cfg06_derived(dut):
    """CFG-07: gia tri dan xuat vet can: K x stride x pad x moi kich thuoc 1..256 (h va w), so tile 1..8."""
    b, rng = await start(dut, 6)
    perms = (lambda i: 257 - i, lambda i: i, lambda i: ((i * 37) % 256) + 1)
    for pad in (0, 1):
        for K in (1, 3, 5):
            for s in (1, 2):
                await b.wr(CFG0, w_cfg0(K, s, pad))
                for pf in (perms if (K, s) == (3, 2) or pad == 1 and s == 1 else perms[:1] + perms[2:]):
                    for i in range(1, 257):
                        await b.wr(CFG2, w_cfg2(i, pf(i)))
                        if i % 64 == 0:
                            await b.rd(CFG2)
    await b.wr(CFG0, w_cfg0(3, 1, 1))
    for i in range(1, 65):
        await b.wr(CFG1, w_cfg1(i, 65 - i))
    for i in range(1, 65):
        await b.wr(CFG1, w_cfg1(i, i))
    await b.idle(1)
    # nhieu kenh x kich thuoc ngau nhien
    for _ in range(1200):
        await b.prog(**rand_valid(rng))
    await b.idle(2)


@cocotb.test()
async def cfg07_read(dut):
    """CFG-08: rdata = 0 khi ren = 0; doc moi dia chi; STATUS to hop theo busy_in; wen va ren cung cycle."""
    b, rng = await start(dut, 7)
    for _ in range(40):
        await b.prog(**rand_valid(rng), junk=True)
        await b.cycle(mk(done_in=rng.randint(0, 1)))
        for a in range(256):
            await b.cycle(mk(ren=1, addr=a, busy=rng.randint(0, 1)))
        for a in ADDRS + (rng.randrange(256),):
            await b.cycle(mk(ren=0, addr=a, busy=rng.randint(0, 1)))
            await b.cycle(mk(ren=0, addr=X, wdata=X, busy=rng.randint(0, 1)))     # ren = wen = 0: dia chi / du lieu la X
        for a in (CFG0, CFG1, CFG2, REQ, POST):                                  # wen va ren cung cycle: doc gia tri cu
            await b.cycle(mk(wen=1, ren=1, addr=a, wdata=rng.getrandbits(32)))
        await b.cycle(mk(wen=1, ren=1, addr=STATUS, wdata=0xFFFFFFFF))
        await b.cycle(mk(wen=1, ren=1, addr=CTRL, wdata=rng.getrandbits(30) << 2))
    await b.idle(2)


@cocotb.test()
async def cfg08_post_cfg(dut):
    """CFG-09: POST_CFG: relu_bypass [0], skip_en [1], skip_shift [6:2]; bit khong dung doc 0."""
    b, rng = await start(dut, 8)
    for en in (0, 1):
        for rb in (0, 1):
            for ss in range(32):
                await b.wr(POST, w_post(rb, en, ss) | (rng.getrandbits(25) << 7))
                await b.rd(POST)
                await b.rd(STATUS)
    await b.wr(POST, 0xFFFFFFFF)
    await b.rd(POST)
    await b.wr(REQ, 0xFFFFFFFF)
    await b.rd(REQ)
    await b.rd(POST)
    await b.idle(1)


@cocotb.test()
async def cfg10_reset_matrix(dut):
    """Reset bat dong bo: 3 kieu x (DONE 0/1) x (ghi/doc trong cycle reset); X."""
    b, rng = await start(dut, 10)
    for how in ("assert_early", "assert_late", "glitch"):
        for done in (0, 1):
            for wr_in in (0, 1):
                await b.prog(**rand_valid(rng), junk=True)
                if done:
                    await b.cycle(mk(done_in=1))
                await b.rd(STATUS)
                inp = mk(wen=wr_in, addr=rng.choice((CFG0, CFG1, CFG2, REQ, POST)), wdata=rng.getrandbits(32), ren=1 - wr_in, busy=0)
                await b.cycle(inp, rst=how)
                if how == "glitch":
                    for a in ADDRS:
                        await b.rd(a)
                else:
                    await b.cycle(mk(wen=1, addr=CFG0, wdata=w_cfg0(3, 1, 1)))   # ghi trong luc con reset: khong co tac dung
                    await b.cycle(mk(ren=1, addr=CFG0), rst="release")
                    await b.rd(CFG0)
                for a in ADDRS:
                    await b.rd(a)
    # reset khi moi dau vao la X; sau do bus la X khi ranh
    b2, _ = await start(dut, 11, x_init=True)
    await b2.prog(**rand_valid(rng))
    for _ in range(30):
        await b2.cycle(mk(wen=0, ren=0, addr=X, wdata=X))
        await b2.cycle(mk(wen=0, ren=0, addr=rng.randrange(256), wdata=X))
    await b2.rd(STATUS)
    await b2.idle(2)


@cocotb.test()
async def cfg11_resnet(dut):
    """9 run ResNet-8 (Muc 7.4): quy trinh host day du, kich thuoc output / pad theo bang."""
    b, rng = await start(dut, 12)
    runs = [(3, 1, 3, 16, 32, 0, 0), (3, 1, 16, 16, 32, 0, 0), (3, 1, 16, 16, 32, 0, 1), (1, 2, 16, 32, 32, 1, 0),
            (3, 2, 16, 32, 32, 0, 0), (3, 1, 32, 32, 16, 0, 1), (1, 2, 32, 64, 16, 1, 0), (3, 2, 32, 64, 16, 0, 0),
            (3, 1, 64, 64, 8, 0, 1)]
    outs = [(32, 1), (32, 1), (32, 1), (16, 0), (16, 0), (16, 1), (8, 0), (8, 0), (8, 1)]
    for r, ((K, s, ci, co, n, rb, sk), (eo, ep)) in enumerate(zip(runs, outs), 1):
        await b.prog(K=K, stride=s, pad=1, inch=ci, outch=co, inh=n, inw=n, rq=rng.randint(5, 12), relu=rb, skip_en=sk,
                     ss=rng.randint(0, 12) if sk else 0)
        await b.rd(STATUS)
        assert val(dut.cfg_error) == 0, f"run {r}: cfg_error"
        for p, e in (("cfg_out_h", eo), ("cfg_out_w", eo), ("cfg_pad_top", ep), ("cfg_pad_left", ep)):
            assert val(getattr(dut, p)) == e, f"run {r}: {p}={val(getattr(dut, p))}, bang spec = {e}"
        assert val(dut.cfg_num_cin_tiles) == -(-ci // 8) and val(dut.cfg_num_cout_tiles) == -(-co // 8), f"run {r}: tiles"
        assert val(dut.cfg_relu_bypass) == rb and val(dut.cfg_skip_en) == sk
        if r % 2 == 0:
            await b.wr(CTRL, 2)
        await b.wr(CTRL, 1)
        n_busy = rng.randint(4, 40)
        for _ in range(n_busy):
            await b.rd(STATUS, busy=1)
        await b.cycle(mk(busy=0, done_in=1, ren=1, addr=STATUS))
        await b.rd(STATUS)
        await b.rd(STATUS)
        COV.h("C12_resnet", f"run{r}")
    await b.idle(2)


@cocotb.test()
async def cfg12_random(dut):
    """Ngau nhien co rang buoc: mo phong FSM (busy sau START, done_in khi het), reset ngau nhien."""
    b, rng = await start(dut, 20)
    busy_left = 0
    pdone = 0
    for it in range(N_RAND):
        phase = (it // 3000) % 4
        w_cfg = (0.15, 0.4, 0.05, 0.25)[phase]
        w_start = (0.1, 0.1, 0.3, 0.15)[phase]
        busy = 1 if busy_left > 0 else 0
        di = 0
        if busy_left == 1:
            di = 1
        elif rng.random() < 0.02:
            di = 1
        r = rng.random()
        rst = None
        if rng.random() < 0.003:
            rst = rng.choice(("assert_early", "assert_late", "glitch"))
        a = None
        inp = None
        if r < w_cfg and busy == 0:
            a = rng.choice((CFG0, CFG1, CFG2, REQ, POST))
            c = rand_valid(rng)
            k = rng.random()
            if a == CFG0:
                w = w_cfg0(c["K"], c["stride"], c["pad"]) if k < 0.75 else rng.getrandbits(32)
            elif a == CFG1:
                w = w_cfg1(c["inch"], c["outch"]) if k < 0.75 else rng.getrandbits(32)
            elif a == CFG2:
                w = w_cfg2(c["inh"], c["inw"]) if k < 0.75 else rng.getrandbits(32)
            elif a == REQ:
                w = rng.getrandbits(32)
            else:
                w = w_post(c["relu"], c["skip_en"], c["ss"] if k < 0.8 else rng.randrange(32)) | (rng.getrandbits(25) << 7 if k > 0.9 else 0)
            inp = mk(wen=1, addr=a, wdata=w, busy=busy, done_in=di, ren=rng.randint(0, 1))
        elif r < w_cfg + w_start:
            w = (rng.getrandbits(30) << 2) | rng.choice((1, 3, 0, 2))
            if busy == 1:
                w &= ~1
            inp = mk(wen=1, addr=CTRL, wdata=w, busy=busy, done_in=di, ren=rng.randint(0, 1))
        elif r < 0.7:
            inp = mk(ren=1, addr=rng.choice(ADDRS + (rng.randrange(256),)), busy=busy, done_in=di,
                     wen=0 if rng.random() < 0.9 else 1, wdata=rng.getrandbits(32) if True else 0)
            if inp["wen"] == 1:
                inp["addr"] = rng.choice((STATUS, 0x1C, 0x20, 0xFF, 0x01, 0x03, 0x0A))        # ghi khong anh huong
        else:
            xa = rng.random() < 0.05
            inp = mk(wen=0, ren=0, addr=X if xa else rng.randrange(256), wdata=X if rng.random() < 0.1 else None, busy=busy, done_in=di)
        # mo phong FSM: sau START hop le, busy = 1 cho den done
        fs = b.model.comb(inp)["frame_start"] if rst is None and not b.rst_low and inp["wen"] == 1 else 0
        await b.cycle(inp, rst=rst)
        if rst is not None:
            busy_left = 0
            if rst == "assert_early":
                await b.cycle(mk(), rst="release")
            elif rst == "assert_late":
                await b.cycle(mk(), rst="release")
        elif fs:
            busy_left = rng.randint(2, 30)
        elif busy_left > 0:
            busy_left -= 1
    await b.idle(2)


@cocotb.test()
async def cfg13_out_of_contract(dut):
    """CFG-13: MO TA hanh vi ngoai hop dong (bench tat kiem tra, khong phai yeu cau): OI-03, OI-04, OI-05."""
    b, rng = await start(dut, 30)
    b.checks = False
    b.contract = False
    d = dut
    obs = {}

    async def drive(inp):
        b._drive(b._fill(inp))
        await Timer(1, "ns")
        r = dict(fs=val(d.frame_start), soft=val(d.soft_reset), rdata=val(d.rdata))
        await FallingEdge(d.clk)
        return r

    await b.prog(K=3, stride=1, pad=1, inch=8, outch=8, inh=8, inw=8)
    await FallingEdge(d.clk)
    obs["START khi busy_in=1, cfg hop le -> frame_start"] = (await drive(mk(wen=1, addr=CTRL, wdata=1, busy=1)))["fs"]
    await b.cycle(mk(busy=1))
    obs["ghi CFG0 (K=5) khi busy_in=1: cfg_kernel_size sau do"] = None
    await drive(mk(wen=1, addr=CFG0, wdata=w_cfg0(5, 1, 1), busy=1))
    obs["ghi CFG0 (K=5) khi busy_in=1: cfg_kernel_size sau do"] = val(d.cfg_kernel_size)
    await drive(mk(wen=1, addr=CFG0, wdata=w_cfg0(3, 1, 1), busy=0))
    # OI-05: VALID, anh nho hon kernel
    await drive(mk(wen=1, addr=CFG0, wdata=w_cfg0(3, 1, 0)))
    await drive(mk(wen=1, addr=CFG2, wdata=w_cfg2(1, 2)))
    await Timer(1, "ns")
    obs["VALID K=3 in=1x2: cfg_error, out_h, out_w"] = (val(d.cfg_error), val(d.cfg_out_h), val(d.cfg_out_w))
    # wen va ren cung cycle
    r = await drive(mk(wen=1, ren=1, addr=CFG0, wdata=w_cfg0(5, 2, 1)))
    obs["wen+ren cung cycle: rdata (gia tri cu)"] = hex(r["rdata"])
    obs["  sau do doc lai CFG0"] = hex((await drive(mk(ren=1, addr=CFG0)))["rdata"])
    for k, v in obs.items():
        dut._log.info(f"[CFG-13] {k}: {v}")


@cocotb.test()
async def zz_coverage(dut):
    if FAST:
        return
    s = COV.summary()
    dut._log.info(f"coverage: {s}")
    miss = COV.missing()
    assert not miss, f"functional coverage chua dat 100%: {miss}"
