"""cocotb testbench cho skip_mem v4.0 (Icarus, 4 trang thai).

Quy uoc thoi gian (giong bias_mem/weight_mem): cycle m bat dau o canh XUONG F_m. Dau vao cycle m duoc lai o F_m,
DUT lay mau o canh len R_m (F_m + 5ns). Dau ra "nhin thay o cycle m" doc o F_m truoc khi lai dau vao
cua cycle m (= trang thai sau canh len R_{m-1}).
Hop dong dau vao (test chinh): <= 2048 word moi lan nap ket thuc bang last_in; khong nap trong luc reset;
khong frame_start cung cycle voi valid_in hoac rd_en; khong doc cung cycle voi ghi. Doc theo thu tu tuan tu tu dia chi 0
(sau frame_start hoac reset). Doc qua so word da nap la khong dinh nghia: bench van cho phep (khong kiem gia tri).
Cac truong hop ngoai hop dong chi duoc MO TA o SKIP-13 (khong phai yeu cau).
"""
import os
import random
from collections import defaultdict

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.types import LogicArray

from skip_model import SkipModel, DEPTH, WBITS, WMASK

SEED = int(os.environ.get("SEED", "1"))
N_RAND = int(os.environ.get("N_RAND", "30000"))
PORT_ONLY = os.environ.get("PORT_ONLY", "0") == "1"
X = object()


def to_int(s):
    return None if s.strip("01") else int(s, 2)


def mk(fs=0, valid=0, data=None, last=0, rd_en=0, exp=None):
    return dict(fs=fs, valid=valid, data=data, last=last, rd_en=rd_en, exp=exp)


def garbage(rng, **kw):
    d = mk(last=rng.randint(0, 1))
    d.update(kw)
    return d


def rnd_word(rng):
    k = rng.random()
    if k < 0.05:
        return 0
    if k < 0.10:
        return WMASK
    if k < 0.15:
        return 1 << rng.randrange(WBITS)
    if k < 0.20:
        return WMASK ^ (1 << rng.randrange(WBITS))
    return rng.getrandbits(WBITS)


def cls_data(v):
    if v is X or v is None:
        return "random"
    if v == 0:
        return "zero"
    if v == WMASK:
        return "ones"
    if v & (v - 1) == 0:
        return "walk1"
    if (~v & WMASK) & ((~v & WMASK) - 1) == 0:
        return "walk0"
    return "random"


def unique_words(rng, n):
    seen, out = set(), []
    while len(out) < n:
        w = rng.getrandbits(WBITS)
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out


# ---------------------------------------------------------------- coverage
class Cov:
    def __init__(self):
        self.hit = defaultdict(set)
        self.exp = defaultdict(set)
        e = self.exp
        e["C1_load_len"] = {"1", "2-7", "8-63", "64-511", "512-1023", "1024-2047", "2048"}
        e["C3_data"] = {"zero", "ones", "walk1", "walk0", "random"}
        e["C4_written_addr"] = {str(a) for a in range(DEPTH)}
        e["C5_read_addr"] = {str(a) for a in range(DEPTH)}
        e["C6_read_pattern"] = {"run1", "run2-3", "run4+", "gap1", "gap2-3", "gap4+"}
        e["C7_fs_at_wptr"] = {"0", "1-2046", "2047"}
        e["C7_fs_at_rptr"] = {"0", "1-2046", "2047"}
        for ph in ("early", "late"):
            for p in ("ptr0", "ptr_mid"):
                for r in ("rd_idle", "rd_busy"):
                    e["C8_reset_ctx"].add((ph, p, r))
        e["C9_x"] = {"x_data_idle", "x_last_idle", "x_all_reset"}
        e["C10_unknown_read"] = {"unwritten_addr_read"}
        e["C11_last"] = {"last_garbage_idle", "valid_last_both"}
        e["C12_resnet"] = {"run3_2048", "run6_1024", "run9_512"}
        e["C13_reset_rptr"] = {"reset_with_rptr_mid"}

    def h(self, g, k):
        self.hit[g].add(k)

    def missing(self):
        return {g: sorted(map(str, self.exp[g] - self.hit[g]))[:10] for g in self.exp if self.exp[g] - self.hit[g]}

    def summary(self):
        return {g: f"{len(self.hit[g] & self.exp[g])}/{len(self.exp[g])}" for g in self.exp}


COV = Cov()
ALL = []


def lenbin(n):
    return ("1" if n == 1 else "2-7" if n <= 7 else "8-63" if n <= 63 else "64-511" if n <= 511 else
            "512-1023" if n <= 1023 else "1024-2047" if n <= 2047 else "2048")


def runbin(n, pre):
    return f"{pre}1" if n == 1 else f"{pre}2-3" if n <= 3 else f"{pre}4+"


def pbin(p):
    return "0" if p == 0 else "2047" if p == 2047 else "1-2046"


# ---------------------------------------------------------------- bench
class Bench:
    def __init__(self, dut, rng):
        self.d, self.rng = dut, rng
        self.model = SkipModel()
        self.m = 0
        self.armed = False
        self.checks = True
        self.rst_low = True
        self.soft = []
        self.n_reads = self.n_writes = self.n_cycles = 0
        self.load_len = 0
        self.run_len = self.gap_len = 0
        self.prev_rd = 0
        self.pend_exp = None
        self.chk_addr = None
        ALL.append(self)

    @classmethod
    async def create(cls, dut, rng, x_init=False):
        self = cls(dut, rng)
        d = dut
        d.rst_n.value = 0
        xin = dict(data=X, last=X)
        self._drive(self._fill(mk(**xin) if x_init else mk()))
        cocotb.start_soon(Clock(d.clk, 10, unit="ns").start())
        await FallingEdge(d.clk)
        for _ in range(3):
            await self.cycle(mk(**xin) if x_init else mk())
        if x_init:
            COV.h("C9_x", "x_all_reset")
        self.resync()
        self.armed = True
        await self.cycle(mk(), rst="release")
        return self

    def resync(self):
        self.model.mem = self._dut_mem()

    def _dut_mem(self):
        mem = self.d.dut.mem
        return [to_int(str(mem[a].value)) for a in range(DEPTH)]

    def full_check(self, tag=""):
        ent = self._dut_mem()
        mo = self.model
        for a in range(DEPTH):
            if mo.mem[a] is None:
                if ent[a] is not None:
                    self._fail(f"{tag} mem[{a}] bi ghi ngoai du kien (mo hinh coi la chua nap)")
            elif ent[a] != mo.mem[a]:
                self._fail(f"{tag} mem[{a}] = {ent[a] and hex(ent[a])}, mong doi {hex(mo.mem[a])} (REQ-SKIP-01)")

    def _fill(self, inp):
        i = dict(inp)
        if i["data"] is None:
            assert i["valid"] != 1, "testbench: valid khong co data"
            i["data"] = self.rng.getrandbits(WBITS)
        return i

    @staticmethod
    def _sv(sig, val, w):
        sig.value = LogicArray("X" * w) if val is X else val

    def _drive(self, inp):
        d = self.d
        assert inp["data"] is X or 0 <= inp["data"] <= WMASK, "testbench: data ngoai dai 64 bit"
        self._sv(d.frame_start, inp["fs"], 1)
        self._sv(d.valid_in, inp["valid"], 1)
        self._sv(d.data_in, inp["data"], WBITS)
        self._sv(d.last_in, inp["last"], 1)
        self._sv(d.rd_en, inp["rd_en"], 1)

    def _snap(self):
        d = self.d
        return (str(d.rd_valid.value), str(d.rd_skip_flat.value), str(d.dbg_wr_ptr.value), str(d.dbg_rd_ptr.value))

    def _fail(self, msg):
        raise AssertionError(f"[cycle {self.m}] {msg}")

    def _check_outputs(self):
        d, mo, m = self.d, self.model, self.m
        if not d.rd_valid.value.is_resolvable:
            self._fail("rd_valid chua X/Z")
        if int(d.rd_valid.value) != mo.rv:
            self._fail(f"rd_valid={int(d.rd_valid.value)}, mong doi {mo.rv} (REQ-SKIP-04)")
        got = to_int(str(d.rd_skip_flat.value))
        if mo.rv:
            if mo.rd is not None and got != mo.rd:
                self._fail(f"rd_skip sai (REQ-SKIP-04/05): got={got and hex(got)}, exp={hex(mo.rd)}")
            if self.pend_exp is not None and got != self.pend_exp:
                self._fail(f"rd_skip khac word nap thu k (REQ-SKIP-06): got={got and hex(got)}, exp={hex(self.pend_exp)}")
        else:
            if mo.rd is not None and got != mo.rd:
                self.soft.append(f"[cycle {m}] rd_skip khong giu gia tri khi rd_valid=0")
        if not PORT_ONLY:
            self._check_internal()

    def _check_internal(self):
        d, mo = self.d, self.model
        for nm, sig, exp in (("wr_ptr", d.dbg_wr_ptr, mo.wptr), ("rd_ptr", d.dbg_rd_ptr, mo.rptr)):
            if not sig.value.is_resolvable or int(sig.value) != exp:
                self._fail(f"{nm}={sig.value}, mong doi {exp} (REQ-SKIP-01/02/04)")
        if self.chk_addr is not None:
            a = self.chk_addr
            got = to_int(str(d.dbg_word.value))
            if got != mo.mem[a]:
                self._fail(f"mem[{a}]={got and hex(got)}, mong doi {mo.mem[a] and hex(mo.mem[a])} (REQ-SKIP-01)")
            self.chk_addr = None

    def _assert_reset(self, phase):
        c = self.model
        COV.h("C8_reset_ctx", (phase, "ptr0" if c.wptr == 0 else "ptr_mid", "rd_busy" if (self.prev_rd or c.rv) else "rd_idle"))
        if c.rptr not in (0,):
            COV.h("C13_reset_rptr", "reset_with_rptr_mid")
        self.d.rst_n.value = 0
        self.rst_low = True
        self.model.reset()
        self.load_len = 0
        self.prev_rd = 0
        self.pend_exp = None
        self.chk_addr = None

    async def _reset_effect(self):
        d = self.d
        await Timer(1, "ns")
        if not d.rd_valid.value.is_resolvable or int(d.rd_valid.value) != 0:
            self._fail("reset bat dong bo khong dua rd_valid ve 0 ngay (spec 0.5)")
        if not PORT_ONLY:
            for nm, sig in (("wr_ptr", d.dbg_wr_ptr), ("rd_ptr", d.dbg_rd_ptr)):
                if not sig.value.is_resolvable or int(sig.value) != 0:
                    self._fail(f"reset bat dong bo khong dua {nm} ve 0 ngay (spec 0.5)")
        if to_int(str(d.rd_skip_flat.value)) != 0:
            self.soft.append(f"[cycle {self.m}] rd_skip khong ve 0 sau reset")

    async def cycle(self, inp, rst=None):
        d, mo = self.d, self.model
        if self.armed and self.checks:
            self._check_outputs()
        self.pend_exp = None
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
        wr_addr = None
        if self.armed and not self.rst_low and self.checks:
            if inp["valid"] and (inp["fs"] or inp["rd_en"]):
                self._fail("testbench: vi pham hop dong (fs/rd_en cung cycle voi valid_in) trong test chinh")
            if inp["fs"] and inp["rd_en"]:
                self._fail("testbench: vi pham hop dong (frame_start cung cycle voi rd_en) trong test chinh")
            self._cov(inp)
            if inp["valid"]:
                wr_addr = mo.wptr
            mo.step(inp["fs"], inp["valid"], inp["data"] if inp["valid"] else 0,
                    inp["last"] if inp["valid"] else 0, inp["rd_en"])
            self.pend_exp = inp["exp"]
        elif self.armed and self.rst_low and inp["valid"] == 1 and self.checks:
            self._fail("testbench: nap trong luc reset (ngoai hop dong)")
        self.chk_addr = wr_addr
        d.dbg_idx.value = wr_addr if wr_addr is not None else 0
        self.prev_rd = inp["rd_en"] if inp["rd_en"] in (0, 1) else 0
        await Timer(1, "ns")
        if self.armed and self.checks:
            if int(d.ready_in.value) != 1:
                self._fail("ready_in khac 1 (REQ-SKIP-01)")
            exp_ld = 1 if (inp["valid"] == 1 and inp["last"] == 1) else 0
            if not d.load_done.value.is_resolvable or int(d.load_done.value) != exp_ld:
                self._fail(f"load_done={d.load_done.value}, mong doi {exp_ld} (REQ-SKIP-03)")
            if rst is None and self._snap() != snap:
                self._fail("dau ra/thanh ghi doi trong cung cycle sau khi doi dau vao (co duong to hop?)")
        if rst == "assert_late":
            await Timer(6, "ns")
            self._assert_reset("late")
            await self._reset_effect()
        elif rst == "glitch":
            await Timer(6, "ns")           # xung reset ngan GIUA hai canh clock: chi reset bat dong bo moi xoa duoc
            self._assert_reset("late")
            await self._reset_effect()
            d.rst_n.value = 1
            self.rst_low = False
        await FallingEdge(d.clk)
        self.m += 1

    def _cov(self, inp):
        mo = self.model
        if inp["valid"]:
            COV.h("C3_data", cls_data(inp["data"]))
            COV.h("C4_written_addr", str(mo.wptr))
            self.load_len += 1
            self.n_writes += 1
            if inp["last"]:
                COV.h("C1_load_len", lenbin(self.load_len))
                self.load_len = 0
        if inp["fs"]:
            COV.h("C7_fs_at_wptr", pbin(mo.wptr))
            COV.h("C7_fs_at_rptr", pbin(mo.rptr))
            self.load_len = 0
        if inp["rd_en"]:
            COV.h("C5_read_addr", str(mo.rptr))
            if mo.mem[mo.rptr] is None:
                COV.h("C10_unknown_read", "unwritten_addr_read")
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
            COV.h("C11_last", "last_garbage_idle")
        if inp["valid"] == 1 and inp["last"] == 1:
            COV.h("C11_last", "valid_last_both")

    async def idle(self, n=2, rng=None):
        for _ in range(n):
            await self.cycle(garbage(rng) if rng else mk())

    async def load(self, words, last=True, gaps=False):
        n = len(words)
        for k, v in enumerate(words):
            await self.cycle(mk(valid=1, data=v, last=1 if (last and k == n - 1) else 0))
            if gaps and self.rng.random() < 0.02:
                for _ in range(self.rng.randint(1, 3)):
                    await self.cycle(garbage(self.rng))

    async def start(self):
        await self.cycle(mk(fs=1))

    async def rd(self, exp=None):
        await self.cycle(mk(rd_en=1, exp=exp))

    async def rd_seq(self, words, gap_p=0.0, burst=False):
        """doc len(words) lan lien tiep (co the xen cycle ranh); lan doc thu k phai tra words[k] (REQ-SKIP-06)."""
        for w in words:
            await self.rd(w)
            if gap_p and self.rng.random() < gap_p:
                await self.idle(self.rng.randint(1, 4), self.rng)

    async def finish(self, tag=""):
        await self.idle(3)
        self.full_check(tag or "cuoi test")


def new_rng(name):
    return random.Random(f"{SEED}-{name}")


# ================================================================= TESTS
@cocotb.test()
async def skip01_fingerprint(dut):
    """SKIP-01 (REQ-SKIP-01, 04, 06): moi dia chi mot word rieng; doc tuan tu 0..2047: lan doc thu k tra word nap thu k."""
    rng = new_rng("s01")
    b = await Bench.create(dut, rng)
    await b.start()
    await b.rd()                                   # doc khi chua nap gi (neu bo nho con chua biet): X tren Icarus
    await b.rd()
    await b.idle(2)
    for n in (2048, 1, 8, 100, 2048):
        words = unique_words(rng, n)
        await b.start()
        await b.load(words)
        await b.idle(1)
        b.full_check(f"n={n}")
        await b.rd_seq(words, gap_p=0.02)
        await b.idle(2, rng)
    await b.finish()


@cocotb.test()
async def skip02_ready_loaddone(dut):
    """SKIP-02/03 (REQ-SKIP-01, 03): ready_in luon 1; load_done = valid & last (to hop) voi moi to hop dau vao."""
    rng = new_rng("s02")
    b = await Bench.create(dut, rng)
    await b.start()
    for _ in range(40):
        for valid in (0, 1):
            for last in (0, 1):
                if valid:
                    await b.cycle(mk(valid=1, last=last, data=rnd_word(rng)))
                else:
                    await b.cycle(mk(last=last, rd_en=rng.randint(0, 1)))
    await b.finish()


@cocotb.test()
async def skip03_pointer_wrap(dut):
    """SKIP-03 (REQ-SKIP-01): lan nap n tu 1..2048 ket thuc bang last_in; lan nap ke tiep bat dau tai 0;
    con tro 11 bit chay den 2047; last_in rac khi valid=0 khong dua con tro ve 0."""
    rng = new_rng("s03")
    b = await Bench.create(dut, rng)
    await b.start()
    lens = [1, 2, 3, 7, 8, 9, 63, 64, 65, 511, 512, 513, 1023, 1024, 1025, 2046, 2047, 2048, 1, 2048]
    for n in lens:
        await b.load([rnd_word(rng) for _ in range(n)], gaps=n < 400 and rng.random() < 0.5)
        await b.load([rnd_word(rng) for _ in range(rng.randint(1, 5))])
        await b.idle(1)
        b.full_check(f"n={n}")
    await b.start()
    await b.load([rnd_word(rng) for _ in range(5)], last=False)
    for _ in range(10):
        await b.cycle(mk(valid=0, last=1))
    await b.load([rnd_word(rng) for _ in range(3)], last=False)
    await b.cycle(mk(valid=1, data=rnd_word(rng), last=1))
    await b.finish()


@cocotb.test()
async def skip04_frame_start(dut):
    """SKIP-04 (REQ-SKIP-02, 04): frame_start dua CA wr_ptr VA rd_ptr ve 0, o nhieu vi tri (wptr x rptr), khong xoa noi dung;
    sau frame_start lan doc dau tra word o dia chi 0."""
    rng = new_rng("s04")
    b = await Bench.create(dut, rng)
    base = unique_words(rng, 2048)
    await b.start()
    await b.load(base)
    for wk in (0, 1, 7, 64, 511, 1024, 2046, 2047):
        for rk in (0, 1, 2, 9, 100, 1500, 2047):
            await b.start()
            if wk:
                await b.load([rnd_word(rng) for _ in range(wk)], last=False)
            await b.rd_seq([None] * rk)                      # doc rk lan (rptr = rk)
            await b.idle(1)
            await b.start()                                    # frame_start: wptr, rptr ve 0
            ws = [rnd_word(rng) for _ in range(3)]
            await b.load(ws)
            await b.idle(1)
            await b.rd_seq(ws)                                 # 3 lan doc dau tra 3 word moi nap
    b.full_check("sau frame_start")
    await b.finish()


@cocotb.test()
async def skip05_read_timing(dut):
    """SKIP-05 (REQ-SKIP-04): doc tre 1 cycle; doc don, burst, khoang trong; rd_ptr chi tang khi rd_en (khoang trong khong bo
    qua word); rd_en=0 thi rd_valid=0, du lieu giu."""
    rng = new_rng("s05")
    b = await Bench.create(dut, rng)
    words = unique_words(rng, 2048)
    await b.start()
    await b.load(words)
    await b.start()
    i = 0
    while i < 2000:
        k = rng.choice(["single", "burst", "gap"])
        if k == "single":
            n = 1
        elif k == "burst":
            n = rng.randint(2, 12)
        else:
            n = 2
        n = min(n, 2048 - i)
        for q in range(n):
            await b.rd(words[i])
            i += 1
            if k == "gap" and q == 0:
                await b.idle(rng.randint(1, 3), rng)
        if k != "burst" or rng.random() < 0.5:
            await b.idle(rng.randint(1, 4), rng)
    await b.finish()


@cocotb.test()
async def skip06_group_order(dut):
    """SKIP-06 (REQ-SKIP-06; Muc 2.2, 7.4): word skip nap theo thu tu word output (oy, ox, cout_tile); lan doc thu g
    (g = chi so group) tra word nap thu g. Cac run co skip cua ResNet-8: run3 (32x32x2 = 2048 word), run6 (16x16x4), run9 (8x8x8)
    cung vai layer nho; doc xen khoang trong nhu pipeline co bubble."""
    rng = new_rng("s06")
    b = await Bench.create(dut, rng)
    for tag, oh, ow, nc in [("run3_2048", 32, 32, 2), ("run6_1024", 16, 16, 4), ("run9_512", 8, 8, 8), (None, 3, 5, 3), (None, 1, 1, 1),
                            (None, 4, 4, 8)]:
        order = [(oy, ox, ct) for oy in range(oh) for ox in range(ow) for ct in range(nc)]
        words = unique_words(rng, len(order))
        await b.start()
        await b.load(words, gaps=len(order) < 600)
        await b.idle(1)
        # group g: doc dung 1 lan (cung nhip last_in_acc: moi group cach nhau >= 1 cycle)
        for g in range(len(order)):
            await b.rd(words[g])
            if rng.random() < 0.3:
                await b.idle(rng.randint(1, 5), rng)
        if tag:
            COV.h("C12_resnet", tag)
        await b.idle(3)
        b.full_check(f"layer {oh}x{ow}x{nc}")
    # layer khong dung skip xen giua: chi frame_start, khong doc; layer sau van bat dau tai 0
    await b.start()
    await b.start()
    ws = unique_words(rng, 7)
    await b.load(ws)
    await b.rd_seq(ws)
    await b.finish()


@cocotb.test()
async def skip07_lane_unpack(dut):
    """SKIP-07 (REQ-SKIP-05): rd_skip[j] = bit [8j +: 8] cua word; moi lane mang byte rieng (co byte am); 8 lane moi lan mot lane."""
    rng = new_rng("s07")
    b = await Bench.create(dut, rng)
    words = []
    for s_ in range(64):
        w = 0
        for lane in range(8):
            w |= ((lane + 1 + 29 * s_) & 0xFF) << (8 * lane)
        words.append(w)
    for lane in range(8):
        for v in (0x80, 0xFF, 0x7F, 0x01):
            words.append(v << (8 * lane))
    await b.start()
    await b.load(words)
    for w in words:
        await b.rd(w)
        got = to_int(str(dut.rd_skip_flat.value))
        assert got is not None
        for j in range(8):
            assert ((got >> (8 * j)) & 0xFF) == ((w >> (8 * j)) & 0xFF), f"lane {j}"
    await b.finish()


@cocotb.test()
async def skip08_bit_patterns(dut):
    """SKIP-08 (REQ-SKIP-01, 05): moi bit trong 64 bit nhan ca 0 va 1 (walking-1/0, cuc tri) o moi dia chi."""
    rng = new_rng("s08")
    b = await Bench.create(dut, rng)
    pats = [1 << k for k in range(WBITS)] + [WMASK ^ (1 << k) for k in range(WBITS)] + [0, WMASK, 0x5555555555555555,
                                                                                         0xAAAAAAAAAAAAAAAA]
    for off in (0, 5, 41):
        words = [pats[(a + off) % len(pats)] for a in range(2048)]
        await b.start()
        await b.load(words)
        await b.idle(1)
        b.full_check(f"mau {off}")
        await b.rd_seq(words)
        await b.idle(2)
    await b.finish()


@cocotb.test()
async def skip09_reset(dut):
    """SKIP-09 (spec 0.5): reset bat dong bo: truoc/sau canh len x con tro 0/giua x doc ban/ranh x xung ngan khong co canh clock.
    wr_ptr, rd_ptr, rd_valid ve 0; noi dung bo nho giu; sau reset (khong can frame_start) nap va doc bat dau tai 0."""
    rng = new_rng("s09")
    b = await Bench.create(dut, rng)
    base = unique_words(rng, 300)
    await b.start()
    await b.load(base)

    async def recover():
        await b.cycle(mk(), rst="release")
        ws = unique_words(rng, rng.randint(1, 12))
        await b.load(ws)                       # sau reset: wptr = 0 (khong can frame_start)
        await b.rd_seq(ws)                     # rptr = 0
        await b.idle(2)

    for phase in ("assert_early", "assert_late"):
        for ptr_mid in (0, 1):
            for rd_busy in (0, 1):
                for _ in range(4):
                    await b.start()
                    if ptr_mid:
                        await b.load([rnd_word(rng) for _ in range(rng.randint(1, 20))], last=False)
                    await b.rd_seq([None] * rng.randint(0, 6))     # rptr != 0 truoc reset
                    if rd_busy and phase == "assert_early":
                        await b.rd()
                        await b.cycle(garbage(rng), rst=phase)
                    elif rd_busy:
                        await b.cycle(mk(rd_en=1), rst=phase)
                    else:
                        await b.idle(1, rng)               # rd_idle that su: khong con doc dang bay
                        await b.cycle(garbage(rng), rst=phase)
                    for _ in range(2):
                        await b.cycle(garbage(rng))
                    await recover()
    for ptr_mid in (0, 1):
        for rd_busy in (0, 1):
            for _ in range(6):
                await b.start()
                if ptr_mid:
                    await b.load([rnd_word(rng) for _ in range(rng.randint(1, 20))], last=False)
                await b.rd_seq([None] * rng.randint(1, 6))
                if rd_busy:
                    await b.cycle(mk(rd_en=1), rst="glitch")
                else:
                    await b.cycle(garbage(rng), rst="glitch")
                ws = unique_words(rng, rng.randint(1, 12))
                await b.load(ws)
                await b.rd_seq(ws)
                await b.idle(2)
    for _ in range(30):
        await b.start()
        await b.load([rnd_word(rng) for _ in range(rng.randint(1, 15))], last=False)
        await b.rd_seq([None] * rng.randint(0, 5))
        await b.cycle(mk(rd_en=1) if rng.random() < 0.5 else mk(), rst=rng.choice(["assert_early", "assert_late"]))
        await b.cycle(mk())
        await recover()
    await b.finish()


@cocotb.test()
async def skip10_x_propagation(dut):
    """SKIP-10 (Icarus): reset khi moi dau vao la X; data/last la X o cycle khong dung thi KHONG anh huong."""
    rng = new_rng("s10")
    b = await Bench.create(dut, rng, x_init=True)
    words = unique_words(rng, 50)
    await b.start()
    await b.load(words)
    for _ in range(60):
        k = rng.choice(["data", "last", "all"])
        if k in ("data", "all"):
            await b.cycle(mk(data=X))
            COV.h("C9_x", "x_data_idle")
        if k in ("last", "all"):
            await b.cycle(mk(last=X))
            COV.h("C9_x", "x_last_idle")
        if k == "all":
            await b.cycle(mk(data=X, last=X))
    await b.start()
    await b.rd_seq([None] * 3)
    ws = unique_words(rng, 4)
    await b.start()
    await b.load(ws[:2], last=False)
    for _ in range(5):
        await b.cycle(mk(data=X, last=X))
    await b.load(ws[2:])
    await b.rd_seq(ws)
    await b.finish()


@cocotb.test()
async def skip11_random(dut):
    """SKIP-11: ngau nhien trong hop dong; mat do nap/doc/frame_start/reset doi theo giai doan."""
    rng = new_rng("s11")
    b = await Bench.create(dut, rng)
    await b.start()
    cnt = 0
    pw = pr = pf = prs = 0.0
    for n in range(N_RAND):
        if n % 300 == 0:
            pw = rng.choice([0.0, 0.2, 0.6, 0.95])
            pr = rng.choice([0.0, 0.3, 0.7, 1.0])
            pf = rng.choice([0.0, 0.005, 0.05])
            prs = rng.choice([0.0, 0.0, 0.003])
        if n % 4000 == 3999:
            b.full_check("tuan hoan")
        r = rng.random()
        if rng.random() < prs:
            await b.cycle(mk(rd_en=1) if rng.random() < 0.5 else garbage(rng), rst=rng.choice(["assert_early", "assert_late"]))
            for _ in range(rng.randint(0, 2)):
                await b.cycle(garbage(rng))
            await b.cycle(garbage(rng), rst="release")
            cnt = 0
            continue
        if r < pw:
            last = 1 if (cnt == DEPTH - 1 or rng.random() < 0.003) else 0
            await b.cycle(mk(valid=1, data=rnd_word(rng), last=last))
            cnt = 0 if last else cnt + 1
        elif r < pw + (1 - pw) * pr:
            await b.cycle(mk(rd_en=1))
        elif rng.random() < pf:
            await b.cycle(mk(fs=1))
            cnt = 0
        else:
            await b.cycle(garbage(rng))
    await b.finish()


@cocotb.test()
async def skip12_realistic_layers(dut):
    """SKIP-12 (spec 7.3, 7.4): chuoi 9 run ResNet-8: run co skip (3, 6, 9) nap 2048/1024/512 word va doc het; run khong skip chi
    frame_start (khong nap, khong doc); moi run sau van bat dau tai 0."""
    rng = new_rng("s12")
    b = await Bench.create(dut, rng)
    skip_sizes = {3: 2048, 6: 1024, 9: 512}
    for run in range(1, 10):
        await b.start()
        if run in skip_sizes:
            words = unique_words(rng, skip_sizes[run])
            await b.load(words, gaps=False)
            await b.idle(2)
            await b.rd_seq(words, gap_p=0.05)
        else:
            await b.idle(rng.randint(5, 40), rng)
        await b.idle(3)
        b.full_check(f"run {run}")
    await b.finish()


@cocotb.test()
async def skip13_out_of_contract(dut):
    """SKIP-13 (MO TA, khong phai yeu cau; kiem tra cua bench tat): hanh vi that cua RTL ngoai hop dong."""
    rng = new_rng("s13")
    b = await Bench.create(dut, rng)
    base = unique_words(rng, 2048)
    await b.start()
    await b.load(base)
    await b.idle(2)
    b.checks = False
    d = dut

    def word(a):
        return to_int(str(d.dut.mem[a].value))

    def drive(**kw):
        b._drive(b._fill(mk(**kw)))

    # (a) frame_start cung cycle voi valid_in
    await b.start()
    await b.load([11, 22, 33], last=False)
    before = [word(a) for a in range(8)]
    drive(fs=1, valid=1, data=555)
    await FallingEdge(d.clk)
    drive()
    await FallingEdge(d.clk)
    after = [word(a) for a in range(8)]
    dut._log.info(f"SKIP-13a: frame_start + valid_in cung cycle (wptr cu = 3): word ghi vao dia chi "
                  f"{[a for a in range(8) if before[a] != after[a]]}; wr_ptr sau = {int(d.dbg_wr_ptr.value)}")
    # (b) frame_start cung cycle voi rd_en (rptr = 5): doc word o rptr cu, roi rptr ve 0
    await b.start()
    await b.load(base[:10], last=True)
    for _ in range(5):
        drive(rd_en=1)
        await FallingEdge(d.clk)
    drive(fs=1, rd_en=1)
    await FallingEdge(d.clk)
    got = to_int(str(d.rd_skip_flat.value))
    drive()
    rp = int(d.dbg_rd_ptr.value)
    await FallingEdge(d.clk)
    dut._log.info(f"SKIP-13b: frame_start + rd_en cung cycle (rptr cu = 5): rd_skip = word dia chi "
                  f"{base.index(got) if got in base else '?'}; rd_ptr sau = {rp} (0 = frame_start thang rd_en)")
    # (c) doc va ghi cung dia chi cung cycle
    await b.start()
    old0 = word(0)
    drive(valid=1, data=0xABCDEF, rd_en=1)
    await FallingEdge(d.clk)
    drive()
    await FallingEdge(d.clk)
    got = to_int(str(d.rd_skip_flat.value))
    dut._log.info(f"SKIP-13c: doc+ghi cung dia chi cung cycle: rd_skip = "
                  f"{'GIA TRI CU' if got == old0 else 'GIA TRI MOI' if got == 0xABCDEF else '?'}; mem[0] sau = {hex(word(0))}")
    # (d) ghi trong luc reset
    await b.start()
    d.rst_n.value = 0
    await Timer(1, "ns")
    drive(valid=1, data=0x123456789)
    await FallingEdge(d.clk)
    await FallingEdge(d.clk)
    drive()
    d.rst_n.value = 1
    await FallingEdge(d.clk)
    dut._log.info(f"SKIP-13d: ghi trong luc reset: mem[0] = {hex(word(0))} (0x123456789 = ghi duoc), wr_ptr = {int(d.dbg_wr_ptr.value)}")
    # (e) doc qua so word da nap (da nap 3 word cho layer nay; bo nho cu con tu layer truoc)
    await b.start()
    await b.load([7, 8, 9])
    vals = []
    for _ in range(6):
        drive(rd_en=1)
        await FallingEdge(d.clk)
        vals.append(to_int(str(d.rd_skip_flat.value)))
    drive()
    dut._log.info(f"SKIP-13e: doc 6 lan sau khi chi nap 3 word: {[hex(v) if v is not None else 'X' for v in vals[1:]]} "
                  f"(lan 4.. la word CU cua layer truoc; spec: khong dinh nghia)")
    # (f) doc 2050 lan: rd_ptr quay vong o 2048
    await b.start()
    await b.load(base)
    first = []
    for k in range(2050):
        drive(rd_en=1)
        await FallingEdge(d.clk)
        if k in (2, 2049):
            first.append(to_int(str(d.rd_skip_flat.value)))
    drive()
    await FallingEdge(d.clk)
    dut._log.info(f"SKIP-13f: doc 2050 lan: lan doc thu 2050 tra word {'0' if first[1] == base[1] else '?'}-quay-vong "
                  f"(rd_ptr 11 bit quay ve 0 o 2048; khong co co bao tran); rd_ptr = {int(d.dbg_rd_ptr.value)}")
    # (g) nap 2050 word khong last: wr_ptr quay vong
    await b.start()
    for k in range(2050):
        drive(valid=1, data=k + 1)
        await FallingEdge(d.clk)
    drive()
    await FallingEdge(d.clk)
    dut._log.info(f"SKIP-13g: 2050 word khong co last_in: wr_ptr = {int(d.dbg_wr_ptr.value)} (quay vong, ghi de dia chi 0, 1); "
                  f"mem[0] = {word(0)}, mem[1] = {word(1)}")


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
