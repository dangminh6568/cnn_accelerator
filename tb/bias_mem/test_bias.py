"""cocotb testbench cho bias_mem v4.0 (Icarus, 4 trang thai).

Quy uoc thoi gian (giong post_processing): cycle m bat dau o canh XUONG F_m. Dau vao cycle m duoc lai o F_m,
DUT lay mau o canh len R_m (F_m + 5ns). Dau ra "nhin thay o cycle m" doc o F_m truoc khi lai dau vao
cua cycle m (= trang thai sau canh len R_{m-1}).
Hop dong dau vao (test chinh): khong nap trong luc reset; khong frame_start cung cycle voi valid_in;
khong doc (rd_en) cung cycle voi ghi (valid_in); rd_base <= 56. Cac truong hop ngoai hop dong
chi duoc MO TA o BMEM-13 (khong phai yeu cau).
"""
import os
import random
from collections import defaultdict

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.types import LogicArray

from bias_model import BiasModel, DEPTH, LANES, I32MIN, I32MAX

SEED = int(os.environ.get("SEED", "1"))
N_RAND = int(os.environ.get("N_RAND", "30000"))
PORT_ONLY = os.environ.get("PORT_ONLY", "0") == "1"
X = object()


# ---------------------------------------------------------------- tien ich
def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def unpack_lanes(sig_str, w, n):
    """sig_str: chuoi '01XZ' MSB truoc. Tra ve list n gia tri (None neu co bit X/Z)."""
    out = []
    L = len(sig_str)
    for j in range(n):
        chunk = sig_str[L - (j + 1) * w: L - j * w]
        out.append(None if any(c not in "01" for c in chunk) else s32(int(chunk, 2)))
    return out


def mk(fs=0, valid=0, data=0, last=0, rd_en=0, rd_base=0):
    return dict(fs=fs, valid=valid, data=data, last=last, rd_en=rd_en, rd_base=rd_base)


def dclass(rng):
    return rng.choice([I32MIN, -1, 0, 1, I32MAX, rng.randint(I32MIN, I32MAX), rng.randint(-1000, 1000),
                       rng.randint(I32MIN, I32MAX)])


def garbage(rng, **kw):
    """Cycle ranh: valid=0, rd_en=0, du lieu/last/rd_base rac."""
    d = mk(data=rng.randint(I32MIN, I32MAX), last=rng.randint(0, 1), rd_base=rng.randint(0, 63))
    d.update(kw)
    return d


def cls_data(v):
    return ("min" if v == I32MIN else "m1" if v == -1 else "zero" if v == 0 else "p1" if v == 1 else
            "max" if v == I32MAX else "neg" if v < 0 else "pos")


# ---------------------------------------------------------------- coverage
class Cov:
    def __init__(self):
        self.hit = defaultdict(set)
        self.exp = defaultdict(set)
        e = self.exp
        e["C1_load_len"] = {"1", "2-7", "8", "9-23", "24", "25-63", "64"}
        e["C2_rd_base"] = {str(b) for b in range(0, 64, 8)} | {"unaligned"}
        e["C3_data"] = {"min", "m1", "zero", "p1", "max", "neg", "pos"}
        e["C4_written_addr"] = {str(a) for a in range(DEPTH)}
        e["C5_read_addr"] = {str(a) for a in range(DEPTH)}
        e["C6_read_pattern"] = {"run1", "run2-3", "run4+", "gap1", "gap2-3", "gap4+"}
        e["C7_fs_at_ptr"] = {"0", "1-62", "63"}
        for ph in ("early", "late"):
            for p in ("ptr0", "ptr_mid"):
                for r in ("rd_idle", "rd_busy"):
                    e["C8_reset_ctx"].add((ph, p, r))
        e["C9_x"] = {"x_data_idle", "x_last_idle", "x_base_idle", "x_all_reset"}
        e["C10_unknown_read"] = {"unwritten_lane_read"}
        e["C11_data_x_addr"] = {"last_garbage_idle", "valid_last_both"}

    def h(self, g, k):
        self.hit[g].add(k)

    def missing(self):
        return {g: sorted(map(str, self.exp[g] - self.hit[g])) for g in self.exp if self.exp[g] - self.hit[g]}

    def summary(self):
        return {g: f"{len(self.hit[g] & self.exp[g])}/{len(self.exp[g])}" for g in self.exp}


COV = Cov()
ALL = []


def lenbin(n):
    return "1" if n == 1 else "2-7" if n <= 7 else "8" if n == 8 else "9-23" if n <= 23 else "24" if n == 24 else \
        "25-63" if n <= 63 else "64"


def runbin(n, pre):
    return f"{pre}1" if n == 1 else f"{pre}2-3" if n <= 3 else f"{pre}4+"


# ---------------------------------------------------------------- bench
class Bench:
    def __init__(self, dut, rng):
        self.d, self.rng = dut, rng
        self.model = BiasModel()
        self.m = 0
        self.armed = False
        self.checks = True
        self.rst_low = True
        self.soft = []
        self.n_reads = self.n_writes = self.n_cycles = 0
        self.load_len = 0
        self.run_len = self.gap_len = 0
        self.prev_rd = 0
        ALL.append(self)

    @classmethod
    async def create(cls, dut, rng, x_init=False):
        self = cls(dut, rng)
        d = dut
        d.rst_n.value = 0
        self._drive(mk() if not x_init else mk(data=X, last=X, rd_base=X))
        cocotb.start_soon(Clock(d.clk, 10, unit="ns").start())
        await FallingEdge(d.clk)
        for _ in range(3):
            await self.cycle(mk() if not x_init else mk(data=X, last=X, rd_base=X))
        if x_init:
            COV.h("C9_x", "x_all_reset")
        self.resync()
        self.armed = True
        await self.cycle(mk(), rst="release")
        return self

    # ---- dong bo mo hinh voi bo nho thuc (noi dung truoc khi nap la khong xac dinh, co the con tu test truoc)
    def resync(self):
        ent = self._dut_mem()
        self.model.mem = list(ent)

    def _dut_mem(self):
        return unpack_lanes(str(self.d.dbg_mem_flat.value), 32, DEPTH)

    # ---- lai dau vao
    def _sv(self, sig, val, w):
        sig.value = LogicArray("X" * w) if val is X else val

    def _drive(self, inp):
        d = self.d
        assert inp["rd_base"] is X or 0 <= inp["rd_base"] <= 63, "testbench: rd_base ngoai dai"
        assert inp["data"] is X or I32MIN <= inp["data"] <= I32MAX, "testbench: data ngoai dai INT32"
        self._sv(d.frame_start, inp["fs"], 1)
        self._sv(d.valid_in, inp["valid"], 1)
        d.data_in.value = LogicArray("X" * 32) if inp["data"] is X else inp["data"] & 0xFFFFFFFF
        self._sv(d.last_in, inp["last"], 1)
        self._sv(d.rd_en, inp["rd_en"], 1)
        d.rd_base.value = LogicArray("X" * 6) if inp["rd_base"] is X else inp["rd_base"]

    def _snap(self):
        d = self.d
        return (str(d.rd_valid.value), str(d.rd_bias_flat.value), str(d.dbg_wr_ptr.value))

    def _fail(self, msg):
        raise AssertionError(f"[cycle {self.m}] {msg}")

    # ---- kiem tra dau ra (trang thai sau canh len truoc)
    def _check_outputs(self):
        d, mo, m = self.d, self.model, self.m
        if not d.rd_valid.value.is_resolvable:
            self._fail("rd_valid chua X/Z")
        if int(d.rd_valid.value) != mo.rv:
            self._fail(f"rd_valid={int(d.rd_valid.value)}, mong doi {mo.rv} (REQ-BMEM-04)")
        got = unpack_lanes(str(d.rd_bias_flat.value), 32, LANES)
        if mo.rv:
            for j in range(LANES):
                if mo.rb[j] is None:
                    continue
                if got[j] != mo.rb[j]:
                    self._fail(f"rd_bias[{j}]={got[j]}, mong doi {mo.rb[j]} (REQ-BMEM-04)\n  got={got}\n  exp={mo.rb}")
        else:
            for j in range(LANES):
                if mo.rb[j] is not None and got[j] != mo.rb[j]:
                    self.soft.append(f"[cycle {m}] rd_bias[{j}] khong giu gia tri khi rd_valid=0 "
                                     f"(got {got[j]}, giu {mo.rb[j]})")
                    break
        if not PORT_ONLY:
            self._check_internal()

    def _check_internal(self):
        d, mo = self.d, self.model
        if not d.dbg_wr_ptr.value.is_resolvable or int(d.dbg_wr_ptr.value) != mo.ptr:
            self._fail(f"wr_ptr={d.dbg_wr_ptr.value}, mong doi {mo.ptr} (REQ-BMEM-01/02)")
        ent = self._dut_mem()
        for a in range(DEPTH):
            if mo.mem[a] is None:
                if ent[a] is not None:
                    self._fail(f"bias_reg[{a}] bi ghi ngoai du kien (mo hinh coi la chua nap): {ent[a]}")
            elif ent[a] != mo.mem[a]:
                self._fail(f"bias_reg[{a}]={ent[a]}, mong doi {mo.mem[a]} (REQ-BMEM-01)")

    def _assert_reset(self, phase):
        c = self.model
        ptr_ctx = "ptr0" if c.ptr == 0 else "ptr_mid"
        COV.h("C8_reset_ctx", (phase, ptr_ctx, "rd_busy" if (self.prev_rd or c.rv) else "rd_idle"))
        self.d.rst_n.value = 0
        self.rst_low = True
        self.model.reset()
        self.load_len = 0
        self.prev_rd = 0

    async def _reset_effect(self):
        d = self.d
        await Timer(1, "ns")
        if not d.rd_valid.value.is_resolvable or int(d.rd_valid.value) != 0:
            self._fail("reset bat dong bo khong dua rd_valid ve 0 ngay (spec 0.5: flop dieu khien co reset)")
        if not PORT_ONLY and (not d.dbg_wr_ptr.value.is_resolvable or int(d.dbg_wr_ptr.value) != 0):
            self._fail("reset bat dong bo khong dua wr_ptr ve 0 ngay (REQ-BMEM-02 / spec 0.5)")
        got = unpack_lanes(str(d.rd_bias_flat.value), 32, LANES)
        if any(g != 0 for g in got):
            self.soft.append(f"[cycle {self.m}] rd_bias khong ve 0 sau reset: {got}")

    # ---- mot cycle
    async def cycle(self, inp, rst=None):
        d, mo = self.d, self.model
        if self.armed and self.checks:
            self._check_outputs()
        if rst == "assert_early":
            self._assert_reset("early")
            await self._reset_effect()
        elif rst == "release":
            d.rst_n.value = 1
            self.rst_low = False
        snap = self._snap()
        self._drive(inp)
        self.n_cycles += 1
        if self.armed and not self.rst_low and self.checks:
            # coverage truoc khi buoc mo hinh
            self._cov(inp)
            if inp["valid"] and (inp["fs"] or inp["rd_en"]):
                self._fail("testbench: vi pham hop dong (fs/rd_en cung cycle voi valid_in) trong test chinh")
            mo.step(inp["fs"], inp["valid"], inp["data"] if inp["valid"] else 0, inp["last"] if inp["valid"] else 0,
                    inp["rd_en"], inp["rd_base"] if inp["rd_en"] else 0)
        elif self.armed and self.rst_low and inp["valid"] and self.checks:
            self._fail("testbench: nap trong luc reset (ngoai hop dong)")
        elif self.armed and not self.rst_low and not self.checks:
            pass
        self.prev_rd = inp["rd_en"] if inp["rd_en"] in (0, 1) else 0
        await Timer(1, "ns")
        if self.armed and self.checks:
            if int(d.ready_in.value) != 1:
                self._fail("ready_in khac 1 (REQ-BMEM-01)")
            exp_ld = 1 if (inp["valid"] == 1 and inp["last"] == 1) else 0
            if not d.load_done.value.is_resolvable or int(d.load_done.value) != exp_ld:
                self._fail(f"load_done={d.load_done.value}, mong doi {exp_ld} (REQ-BMEM-03)")
            if rst is None and self._snap() != snap:
                self._fail("dau ra thanh ghi doi trong cung cycle sau khi doi dau vao (co duong to hop?)")
        if rst == "assert_late":
            await Timer(6, "ns")
            self._assert_reset("late")
            await self._reset_effect()
        elif rst == "glitch":
            # xung reset ngan nam GIUA hai canh clock (khong co canh clock nao thay no): chi reset BAT DONG BO moi xoa duoc
            await Timer(6, "ns")
            self._assert_reset("late")
            await self._reset_effect()
            d.rst_n.value = 1
            self.rst_low = False
        await FallingEdge(d.clk)
        self.m += 1

    def _cov(self, inp):
        mo = self.model
        if inp["valid"]:
            COV.h("C3_data", cls_data(inp["data"]) if inp["data"] is not X else "pos")
            COV.h("C4_written_addr", str(mo.ptr))
            self.load_len += 1
            self.n_writes += 1
            if inp["last"]:
                COV.h("C1_load_len", lenbin(self.load_len))
                self.load_len = 0
        if inp["fs"]:
            COV.h("C7_fs_at_ptr", "0" if mo.ptr == 0 else "63" if mo.ptr == 63 else "1-62")
            self.load_len = 0
        if inp["rd_en"]:
            b = inp["rd_base"]
            COV.h("C2_rd_base", str(b) if b % 8 == 0 else "unaligned")
            for i in range(LANES):
                if b + i < DEPTH:
                    COV.h("C5_read_addr", str(b + i))
                    if mo.mem[b + i] is None:
                        COV.h("C10_unknown_read", "unwritten_lane_read")
            self.n_reads += 1
            if self.gap_len:
                COV.h("C6_read_pattern", runbin(self.gap_len, "gap"))
                self.gap_len = 0
            self.run_len += 1
        else:
            if self.run_len:
                COV.h("C6_read_pattern", runbin(self.run_len, "run"))
                self.run_len = 0
            self.gap_len += 1
        if inp["valid"] == 0 and inp["last"] == 1:
            COV.h("C11_data_x_addr", "last_garbage_idle")
        if inp["valid"] == 1 and inp["last"] == 1:
            COV.h("C11_data_x_addr", "valid_last_both")

    async def idle(self, n=2, rng=None):
        for _ in range(n):
            await self.cycle(garbage(rng) if rng else mk())

    async def load(self, vals, last=True, gaps=False):
        n = len(vals)
        for k, v in enumerate(vals):
            await self.cycle(mk(valid=1, data=v, last=1 if (last and k == n - 1) else 0))
            if gaps and self.rng.random() < 0.3:
                for _ in range(self.rng.randint(1, 3)):
                    await self.cycle(garbage(self.rng))

    async def read(self, base):
        await self.cycle(mk(rd_en=1, rd_base=base))

    async def read_all(self):
        for t in range(8):
            await self.read(8 * t)
        await self.idle(2)


def new_rng(name):
    return random.Random(f"{SEED}-{name}")


# ================================================================= TESTS
@cocotb.test()
async def bmem01_fingerprint_full(dut):
    """BMEM-01 (REQ-BMEM-01, 04): moi dia chi mot gia tri rieng; doc du 8 tile bang doc rieng le va doc lien tiep."""
    rng = new_rng("b01")
    b = await Bench.create(dut, rng)
    vals = [s32((a + 1) * 0x01010101 ^ (a << 24) ^ 0x5A5A5A5A) for a in range(DEPTH)]
    assert len(set(vals)) == DEPTH
    # doc khi CHUA nap gi (neu bo nho con chua biet): lane tra ve X tren Icarus, spec 0.5 noi noi dung khong xac dinh
    await b.read(0)
    await b.read(56)
    await b.idle(2)
    await b.cycle(mk(fs=1))
    await b.load(vals)
    await b.read_all()
    for t in range(8):                         # doc lien tiep moi cycle
        await b.read(8 * t)
    await b.idle(3)
    for t in reversed(range(8)):               # doc nguoc thu tu
        await b.read(8 * t)
        await b.idle(1)
    await b.idle(2)


@cocotb.test()
async def bmem02_ready_loaddone(dut):
    """BMEM-02/03 (REQ-BMEM-01, 03): ready_in luon 1; load_done = valid & last (to hop) voi moi to hop dau vao."""
    rng = new_rng("b02")
    b = await Bench.create(dut, rng)
    await b.cycle(mk(fs=1))
    for _ in range(40):
        for valid in (0, 1):
            for last in (0, 1):
                await b.cycle(mk(valid=valid, last=last, data=dclass(rng), rd_en=0 if valid else rng.randint(0, 1),
                                 rd_base=rng.choice([0, 8, 56])))
    await b.idle(2)


@cocotb.test()
async def bmem04_pointer_wrap(dut):
    """BMEM-04 (REQ-BMEM-01): lan nap n tu 1..64 tu ket thuc bang last_in; lan nap ke tiep bat dau tai 0."""
    rng = new_rng("b04")
    b = await Bench.create(dut, rng)
    await b.cycle(mk(fs=1))
    for n in list(range(1, 65)) + [64, 1, 63, 2, 32, 33]:
        vals = [dclass(rng) for _ in range(n)]
        await b.load(vals, gaps=rng.random() < 0.5)      # last_in o word cuoi
        await b.load([dclass(rng) for _ in range(rng.randint(1, 5))])   # lan nap ke tiep ghi de tu 0
    # last_in rac khi valid=0 khong duoc dua con tro ve 0
    await b.cycle(mk(fs=1))
    await b.load([dclass(rng) for _ in range(5)], last=False)
    for _ in range(10):
        await b.cycle(mk(valid=0, last=1, data=dclass(rng)))
    await b.load([dclass(rng) for _ in range(3)], last=False)       # tiep tuc tai 5..7
    await b.cycle(mk(valid=1, data=7, last=1))
    await b.idle(3)
    await b.read_all()


@cocotb.test()
async def bmem05_frame_start(dut):
    """BMEM-05 (REQ-BMEM-02): frame_start dua wr_ptr ve 0 o MOI vi tri con tro 0..63, khong xoa noi dung."""
    rng = new_rng("b05")
    b = await Bench.create(dut, rng)
    await b.cycle(mk(fs=1))
    await b.load([dclass(rng) for _ in range(64)])        # lap day bo nho lan 1
    for k in range(0, 64):
        await b.cycle(mk(fs=1))
        if k:
            await b.load([dclass(rng) for _ in range(k)], last=False)
        await b.cycle(mk(fs=1, rd_en=rng.randint(0, 1), rd_base=rng.choice([0, 8, 32])))   # fs ket hop doc
        await b.load([dclass(rng) for _ in range(3)])
        if k % 9 == 0:
            await b.read_all()
    await b.idle(3)


@cocotb.test()
async def bmem06_read_timing(dut):
    """BMEM-06 (REQ-BMEM-04): doc tre 1 cycle; doc don, lien tiep, co khoang trong; rd_en=0 thi rd_valid=0 va du lieu giu."""
    rng = new_rng("b06")
    b = await Bench.create(dut, rng)
    await b.cycle(mk(fs=1))
    await b.load([dclass(rng) for _ in range(64)])
    await b.idle(2)
    for _ in range(600):
        k = rng.choice(["single", "burst", "gap"])
        if k == "single":
            await b.read(8 * rng.randint(0, 7))
            await b.idle(rng.randint(1, 4), rng)
        elif k == "burst":
            for _ in range(rng.randint(2, 12)):
                await b.read(8 * rng.randint(0, 7))
        else:
            await b.read(8 * rng.randint(0, 7))
            await b.idle(rng.randint(1, 3), rng)
            await b.read(8 * rng.randint(0, 7))
    await b.idle(3)


@cocotb.test()
async def bmem07_rd_base_sweep(dut):
    """BMEM-07 (REQ-BMEM-04): moi rd_base 0..56 (ke ca khong can theo 8, theo cong thuc cua spec) cho du 8 lane."""
    rng = new_rng("b07")
    b = await Bench.create(dut, rng)
    await b.cycle(mk(fs=1))
    await b.load([s32(0x10000000 * ((a % 7) + 1) + a * 12345 - 6 * 1000 * 1000) for a in range(64)])
    for base in range(0, 57):
        await b.read(base)
        await b.cycle(mk())
    for base in range(56, -1, -1):
        await b.read(base)
    await b.idle(3)


@cocotb.test()
async def bmem08_bit_patterns(dut):
    """BMEM-08 (REQ-BMEM-01, 04): moi bit cua moi dia chi nhan ca 0 va 1 (walking-1/0, cuc tri), doc lai bang port."""
    rng = new_rng("b08")
    b = await Bench.create(dut, rng)
    pats = [s32(1 << k) for k in range(32)] + [s32(~(1 << k)) for k in range(32)] + \
           [0, -1, I32MIN, I32MAX, 0x55555555, s32(0xAAAAAAAA), 1, -2]
    await b.cycle(mk(fs=1))
    for s in range(len(pats)):
        await b.load([pats[(a + s) % len(pats)] for a in range(64)])
        if s % 8 == 0:
            await b.read_all()
    await b.read_all()


@cocotb.test()
async def bmem09_reset(dut):
    """BMEM-09 (spec 0.5, REQ-BMEM-02): reset bat dong bo: truoc/sau canh len x con tro 0/giua x doc ban/ranh.
    wr_ptr ve 0, rd_valid ve 0, noi dung bo nho giu nguyen; nap lai sau reset bat dau tai 0."""
    rng = new_rng("b09")
    b = await Bench.create(dut, rng)
    await b.cycle(mk(fs=1))
    await b.load([dclass(rng) for _ in range(64)])
    for phase in ("assert_early", "assert_late"):
        for ptr_mid in (0, 1):
            for rd_busy in (0, 1):
                for _ in range(4):
                    await b.cycle(mk(fs=1))
                    if ptr_mid:
                        await b.load([dclass(rng) for _ in range(rng.randint(1, 20))], last=False)
                    else:
                        await b.idle(2)
                    if rd_busy and phase == "assert_early":
                        # doc o cycle TRUOC: luc reset, rd_valid_q = 1 dang cho => reset phai xoa no
                        await b.read(8 * rng.randint(0, 7))
                        await b.cycle(garbage(rng), rst=phase)
                    elif rd_busy:
                        # reset sau canh len cua chinh cycle doc
                        await b.cycle(mk(rd_en=1, rd_base=8 * rng.randint(0, 7)), rst=phase)
                    else:
                        await b.cycle(garbage(rng), rst=phase)
                    for _ in range(2):                           # giu reset, khong nap (hop dong)
                        await b.cycle(garbage(rng))
                    await b.cycle(mk(), rst="release")
                    await b.load([dclass(rng) for _ in range(rng.randint(1, 12))])
                    await b.read_all()
    # xung reset ngan KHONG co canh clock (spec 0.5: reset bat dong bo): con tro ve 0 va rd_valid ve 0 ngay
    for ptr_mid in (0, 1):
        for rd_busy in (0, 1):
            for _ in range(6):
                await b.cycle(mk(fs=1))
                if ptr_mid:
                    await b.load([dclass(rng) for _ in range(rng.randint(1, 20))], last=False)
                if rd_busy:
                    await b.cycle(mk(rd_en=1, rd_base=8 * rng.randint(0, 7)), rst="glitch")
                else:
                    await b.cycle(garbage(rng), rst="glitch")
                await b.load([dclass(rng) for _ in range(rng.randint(1, 12))])   # khong frame_start: phai bat dau tai 0
                await b.read_all()
    # reset giua luong lien tuc
    for _ in range(40):
        await b.load([dclass(rng) for _ in range(rng.randint(1, 15))], last=False)
        await b.cycle(mk(rd_en=1, rd_base=8 * rng.randint(0, 7)) if rng.random() < 0.5 else mk(),
                      rst=rng.choice(["assert_early", "assert_late"]))
        await b.cycle(mk())
        await b.cycle(mk(), rst="release")
        await b.load([dclass(rng) for _ in range(rng.randint(1, 64))])
        await b.read(8 * rng.randint(0, 7))
        await b.idle(2)


@cocotb.test()
async def bmem10_x_propagation(dut):
    """BMEM-10 (Icarus): reset khi moi dau vao la X; data/last/rd_base la X o cycle khong dung thi KHONG anh huong."""
    rng = new_rng("b10")
    b = await Bench.create(dut, rng, x_init=True)
    await b.cycle(mk(fs=1))
    await b.load([dclass(rng) for _ in range(64)])
    for _ in range(80):
        k = rng.choice(["data", "last", "base", "all"])
        if k in ("data", "all"):
            await b.cycle(mk(data=X))
            COV.h("C9_x", "x_data_idle")
        if k in ("last", "all"):
            await b.cycle(mk(last=X))
            COV.h("C9_x", "x_last_idle")
        if k in ("base", "all"):
            await b.cycle(mk(rd_base=X))
            COV.h("C9_x", "x_base_idle")
        if k == "all":
            await b.cycle(mk(data=X, last=X, rd_base=X))
        if rng.random() < 0.3:
            await b.read(8 * rng.randint(0, 7))
    # giua mot lan nap do dang: cycle ranh co du lieu X khong lam hong con tro
    await b.cycle(mk(fs=1))
    await b.load([dclass(rng) for _ in range(6)], last=False)
    for _ in range(5):
        await b.cycle(mk(data=X, last=X, rd_base=X))
    await b.load([dclass(rng) for _ in range(4)])
    await b.read_all()


@cocotb.test()
async def bmem11_random(dut):
    """BMEM-11: ngau nhien trong hop dong; mat do nap/doc/frame_start/reset doi theo giai doan."""
    rng = new_rng("b11")
    b = await Bench.create(dut, rng)
    await b.cycle(mk(fs=1))
    await b.load([dclass(rng) for _ in range(64)])
    pw = pr = pf = prs = 0.0
    for n in range(N_RAND):
        if n % 300 == 0:
            pw = rng.choice([0.0, 0.2, 0.6, 0.95])
            pr = rng.choice([0.0, 0.3, 0.7, 1.0])
            pf = rng.choice([0.0, 0.01, 0.1])
            prs = rng.choice([0.0, 0.0, 0.003])
        rstk = None
        if rng.random() < prs:
            rstk = rng.choice(["assert_early", "assert_late"])
        base = 8 * rng.randint(0, 7) if rng.random() < 0.85 else rng.randint(0, 56)
        r = rng.random()
        if rstk:
            await b.cycle(mk(rd_en=1 if rng.random() < 0.5 else 0, rd_base=base) if rng.random() < 0.5 else garbage(rng),
                          rst=rstk)
            for _ in range(rng.randint(0, 2)):
                await b.cycle(garbage(rng))
            await b.cycle(garbage(rng), rst="release")
            continue
        if r < pw:
            await b.cycle(mk(valid=1, data=dclass(rng), last=1 if rng.random() < 0.08 else 0))
        elif r < pw + (1 - pw) * pr:
            await b.cycle(mk(rd_en=1, rd_base=base, fs=1 if rng.random() < pf else 0))
        else:
            await b.cycle(garbage(rng, fs=1 if rng.random() < pf else 0))
    await b.idle(3)


@cocotb.test()
async def bmem12_realistic_layers(dut):
    """BMEM-12 (spec 7.3): chuoi layer thuc te; layer sau nap It hon (chi out_channels gia tri, khong nap du lane)."""
    rng = new_rng("b12")
    b = await Bench.create(dut, rng)
    for cout in [64, 20, 16, 8, 24, 32, 40, 56, 64, 1, 3, 17]:
        tiles = (cout + 7) // 8
        await b.cycle(mk(fs=1))
        full = rng.random() < 0.5
        n = tiles * 8 if full else cout
        await b.load([dclass(rng) for _ in range(n)], gaps=True)
        for t in range(tiles):
            await b.read(8 * t)
        await b.idle(3)
    await b.read_all()


@cocotb.test()
async def bmem13_out_of_contract(dut):
    """BMEM-13 (MO TA, khong phai yeu cau; kiem tra cua bench tat): hanh vi that cua RTL ngoai hop dong."""
    rng = new_rng("b13")
    b = await Bench.create(dut, rng)
    await b.cycle(mk(fs=1))
    await b.load([100 + a for a in range(64)])
    await b.idle(2)
    b.checks = False
    d = dut

    def mem():
        return unpack_lanes(str(d.dbg_mem_flat.value), 32, DEPTH)

    # (a) frame_start cung cycle voi valid_in
    await b.cycle(mk(fs=1))
    await b.load([7, 8, 9], last=False)               # ptr = 3
    before = mem()
    await b.cycle(mk(fs=1, valid=1, data=555))
    await b.cycle(mk())
    after = mem()
    changed = [a for a in range(64) if before[a] != after[a]]
    dut._log.info(f"BMEM-13a: frame_start + valid_in cung cycle, ptr cu=3: word 555 ghi vao dia chi {changed}; "
                  f"wr_ptr sau = {int(d.dbg_wr_ptr.value)}")
    # (b) doc va ghi cung dia chi cung cycle
    await b.cycle(mk(fs=1))
    await b.load([1000 + a for a in range(8)], last=False)       # ptr = 8, mem[0..7]=1000..1007
    await b.cycle(mk(fs=1))
    await b.cycle(mk(valid=1, data=-77, rd_en=1, rd_base=0))      # ghi mem[0] = -77, doc tile 0 cung cycle
    await b.cycle(mk())
    got = unpack_lanes(str(d.rd_bias_flat.value), 32, LANES)
    dut._log.info(f"BMEM-13b: doc+ghi cung dia chi cung cycle: rd_bias[0]={got[0]} "
                  f"({'GIA TRI CU' if got[0] == 1000 else 'GIA TRI MOI' if got[0] == -77 else '?'}), mem[0] sau={mem()[0]}")
    # (c) ghi trong luc reset
    await b.cycle(mk(fs=1))
    d.rst_n.value = 0
    await Timer(1, "ns")
    d.valid_in.value = 1
    d.data_in.value = 0x12345678
    await FallingEdge(d.clk)
    await FallingEdge(d.clk)
    d.valid_in.value = 0
    d.rst_n.value = 1
    await FallingEdge(d.clk)
    dut._log.info(f"BMEM-13c: ghi trong luc reset: mem[0]={mem()[0]} (0x12345678={0x12345678}), wr_ptr={int(d.dbg_wr_ptr.value)}")
    # (d) rd_base 57..63: chi so vuot 63
    await b.cycle(mk(fs=1))
    await b.load([300 + a for a in range(64)])
    for base in (57, 60, 63):
        d.rd_en.value = 1
        d.rd_base.value = base
        await FallingEdge(d.clk)
        d.rd_en.value = 0
        got = unpack_lanes(str(d.rd_bias_flat.value), 32, LANES)
        dut._log.info(f"BMEM-13d: rd_base={base}: lane={got} (lane co chi so >= 64 la {'X' if None in got else 'co gia tri'})")
    await FallingEdge(d.clk)
    # (e) lane chua nap: doc o layer sau con lai gia tri cu
    await b.cycle(mk(fs=1))
    await b.load([-1000 - a for a in range(20)])            # layer moi chi nap 20 bias (Cout=20)
    d.rd_en.value = 1
    d.rd_base.value = 16
    await FallingEdge(d.clk)
    d.rd_en.value = 0
    got = unpack_lanes(str(d.rd_bias_flat.value), 32, LANES)
    dut._log.info(f"BMEM-13e: tile 2 (kenh 16..23) sau khi chi nap 20 bias: {got} (lane 4..7 la gia tri CU cua layer truoc)")


@cocotb.test()
async def zz_coverage_and_soft(dut):
    """Tong ket: functional coverage 100% va canh bao mem."""
    if os.environ.get("COCOTB_TEST_FILTER"):
        return
    soft = [s for b in ALL for s in b.soft]
    dut._log.info(f"THONG KE: {sum(b.n_cycles for b in ALL)} cycle, {sum(b.n_writes for b in ALL)} lan ghi, "
                  f"{sum(b.n_reads for b in ALL)} lan doc, PORT_ONLY={int(PORT_ONLY)}")
    dut._log.info(f"SOFT_WARNINGS={len(soft)} " + (str(soft[:4]) if soft else ""))
    dut._log.info("FUNCTIONAL COVERAGE: " + str(COV.summary()))
    miss = COV.missing()
    assert not miss, f"coverage con thieu: {miss}"
    dut._log.info("ALL_COV=1")
