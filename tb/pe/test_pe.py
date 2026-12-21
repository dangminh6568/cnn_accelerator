"""Testbench cocotb cho module `pe` -- thuc hien vplan_pe.md (PE-01..PE-09).

Quy uoc lay mau (vplan muc 6): moi cycle bat dau o canh XUONG clk:
  1. doc dau ra (ket qua cua canh len vua qua) -> so voi model
  2. lai dau vao moi (va rst_n, neu can) -> canh len ke tiep se lay mau
Ha rst_n o canh xuong = reset bat dong bo, giua cycle (khong trung canh len).
"""
import os
import random
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotb.types import LogicArray

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "model"))
from pe_model import PEModel  # noqa: E402

SEED = int(os.environ.get("SEED", "12345"))
EXTREMES = [-128, -127, -2, -1, 0, 1, 2, 126, 127]


# --------------------------------------------------------------------------- coverage
def cls7(v):
    if v == -128: return "-128"
    if v <= -2: return "-127..-2"
    if v == -1: return "-1"
    if v == 0: return "0"
    if v == 1: return "1"
    if v <= 126: return "2..126"
    return "127"


C7 = ["-128", "-127..-2", "-1", "0", "1", "2..126", "127"]


def lenbin(n):
    return "1" if n == 1 else "2" if n == 2 else "3-8" if n <= 8 else ">8"


class Cov:
    def __init__(self):
        self.w = set(); self.a = set(); self.cross = set(); self.res = set()
        self.run = set(); self.gap = set(); self.rst = set(); self.first_after_rst = 0
        self._run = 0; self._gap = 0

    def txn(self, w, a, p):
        self.w.add(cls7(w)); self.a.add(cls7(a)); self.cross.add((cls7(w), cls7(a)))
        if p == 16384: self.res.add("max")
        elif p == -16256: self.res.add("min")
        elif p < 0: self.res.add("<0")
        elif p == 0: self.res.add("=0")
        else: self.res.add(">0")

    def valid_seq(self, v):
        if v:
            if self._gap: self.gap.add(lenbin(self._gap)); self._gap = 0
            self._run += 1
        else:
            if self._run: self.run.add(lenbin(self._run)); self._run = 0
            self._gap += 1

    def report(self):
        items = [
            ("COV-01 weight class", len(self.w), 7),
            ("COV-01 act class", len(self.a), 7),
            ("COV-02 cross w x a", len(self.cross), 49),
            ("COV-03 result class", len(self.res), 5),
            ("COV-04 run length", len(self.run), 4),
            ("COV-05 gap length", len(self.gap), 4),
            ("COV-06 reset state", len(self.rst), 8),
            ("COV-07 first txn after reset", self.first_after_rst, 1),
        ]
        ok = True
        lines = []
        for n, got, tot in items:
            ok &= got >= tot
            lines.append(f"  {n:34s} {got}/{tot} {'OK' if got >= tot else 'MISS'}")
        return ok, "\n".join(lines)


COV = Cov()
SOFT_FAILS = []          # SVA-04 (kiem mem)


# --------------------------------------------------------------------------- TB
class TB:
    def __init__(self, dut):
        self.dut = dut
        self.m = PEModel()
        self.errors = 0
        self.rst_n = 1
        self.last_valid_out = 0
        self.last_data_zero = True
        self.after_rst_pending = False
        self.cycles = 0

    def fail(self, msg):
        self.errors += 1
        self.dut._log.error(msg)
        if self.errors > 20:
            raise AssertionError("qua nhieu loi, dung")

    def _drive(self, valid, w, a, rst_n):
        d = self.dut
        d.valid_in.value = valid
        d.weight_in.value = w & 0xFF if w is not None else LogicArray("XXXXXXXX")
        d.act_in.value = a & 0xFF if a is not None else LogicArray("XXXXXXXX")
        d.rst_n.value = rst_n

    def _read(self):
        d = self.dut
        vo = d.valid_out.value
        do = d.data_out.value
        return vo, do

    def check_outputs(self, tag):
        vo, do = self._read()
        # SVA-06: khong X/Z
        if not vo.is_resolvable:
            self.fail(f"[{tag}] valid_out la X/Z"); return
        if not do.is_resolvable:
            self.fail(f"[{tag}] data_out la X/Z (valid_out={int(vo)})"); return
        v = int(vo)
        dv = do.to_signed() if hasattr(do, "to_signed") else do.signed_integer
        if v != self.m.valid:
            self.fail(f"[{tag}] valid_out={v}, model={self.m.valid}")
        elif self.m.valid and dv != self.m.data:
            self.fail(f"[{tag}] data_out={dv}, model={self.m.data}")
        elif not self.m.valid and dv != self.m.data:
            SOFT_FAILS.append((tag, dv, self.m.data))   # SVA-04 mem
        self.last_valid_out = v
        self.last_data_zero = (dv == 0)

    async def cycle(self, valid, w, a, rst_n=1, tag=""):
        """Chay 1 cycle. Goi tai canh xuong clk."""
        d = self.dut
        if rst_n == 0 and self.rst_n == 1:
            # ghi COV-06 truoc khi ha reset
            self.cov_rst(valid)
            self.m.async_reset()
            self._drive(valid, w, a, 0)
            await Timer(1, "ns")                 # SVA-05: ve 0 ngay (truoc canh len)
            vo, do = self._read()
            if not (vo.is_resolvable and do.is_resolvable and int(vo) == 0 and int(do) == 0):
                self.fail(f"[{tag}] reset bat dong bo: dau ra khong ve 0 ngay (vo={vo}, do={do})")
            self.rst_n = 0
            await RisingEdge(d.clk)
            await FallingEdge(d.clk)
            self.check_outputs(tag + "/rst")
            self.cycles += 1
            return
        # cycle thuong (hoac dang trong reset)
        self._drive(valid, w, a, rst_n)
        if rst_n == 1 and self.rst_n == 0:
            self.rst_n = 1
            self.after_rst_pending = True
        if rst_n == 1:
            # Khong co duong to hop vao->ra: doi dau vao xong, dau ra van la trang thai cu
            await Timer(1, "ns")
            self.check_outputs(tag + "/comb")
        await RisingEdge(d.clk)
        self.m.edge(rst_n, valid, w if w is not None else 0, a if a is not None else 0)
        await FallingEdge(d.clk)
        if rst_n == 0:
            self.rst_n = 0
        if valid and rst_n:
            COV.txn(w, a, w * a)
            if self.after_rst_pending:
                COV.first_after_rst += 1
        if rst_n:
            COV.valid_seq(valid)
            self.after_rst_pending = False
        self.check_outputs(tag)
        self.cycles += 1

    def cov_rst(self, valid_in_now):
        COV.rst.add((int(valid_in_now), self.last_valid_out, self.last_data_zero))

    async def gap(self, n=1, garbage=True, tag="gap"):
        for _ in range(n):
            if garbage:
                w = random.choice(EXTREMES + [random.randint(-128, 127)])
                a = random.choice(EXTREMES + [random.randint(-128, 127)])
            else:
                w = a = 0
            await self.cycle(0, w, a, 1, tag)

    async def reset(self, n=2, valid_during=0):
        await self.cycle(valid_during, 5, 5, 0, "reset")
        for _ in range(n - 1):
            await self.cycle(valid_during, 5, 5, 0, "reset")
        # nha reset: cycle ke tiep rst_n=1 (dong bo voi clk)


async def start(dut, x_inputs=False):
    random.seed(SEED)
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    tb = TB(dut)
    # reset tu dau (PE-09: flop chua khoi tao -> X)
    dut.rst_n.value = 0
    dut.valid_in.value = 0
    if x_inputs:
        dut.weight_in.value = LogicArray("XXXXXXXX")
        dut.act_in.value = LogicArray("XXXXXXXX")
    else:
        dut.weight_in.value = 0
        dut.act_in.value = 0
    await Timer(1, "ns")
    await FallingEdge(dut.clk)
    tb.rst_n = 0
    tb.m.async_reset()
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    tb.check_outputs("init-reset")
    return tb


def finish(tb, name):
    assert tb.errors == 0, f"{name}: {tb.errors} loi"


# --------------------------------------------------------------------------- tests
@cocotb.test()
async def pe01_single(dut):
    """PE-01: phep nhan don le + do tre 1 cycle."""
    tb = await start(dut)
    await tb.cycle(0, 0, 0, 1, "pe01-idle")
    for w, a in [(3, 4), (-3, 4), (3, -4), (-3, -4), (0, 5)]:
        await tb.cycle(1, w, a, 1, f"pe01 {w}*{a}")
        await tb.gap(2, tag="pe01-gap")
    finish(tb, "PE-01")


@cocotb.test()
async def pe02_exhaustive(dut):
    """PE-02: vet can 65 536 cap, valid lien tiep moi cycle."""
    tb = await start(dut)
    await tb.cycle(0, 0, 0, 1, "pe02-idle")
    # cuc tri dat ten truoc (log de doc)
    for w, a in [(-128, -128), (-128, 127), (127, 127), (0, 0), (1, -1), (-1, -1), (127, -128)]:
        await tb.cycle(1, w, a, 1, f"pe02 corner {w}*{a}")
    for w in range(-128, 128):
        for a in range(-128, 128):
            await tb.cycle(1, w, a, 1, f"pe02 {w}*{a}")
    await tb.gap(2)
    finish(tb, "PE-02")


@cocotb.test()
async def pe03_pe04_pe05_random_valid(dut):
    """PE-03/04/05: valid ngau nhien co gap + rac khi valid=0; xung don le."""
    tb = await start(dut)
    # PE-04: xung don le, chuoi gap dai, valid-nghi-valid
    for gap in [1, 1, 2, 3, 8, 9, 20]:
        await tb.cycle(1, random.randint(-128, 127), random.randint(-128, 127), 1, "pe04-pulse")
        await tb.gap(gap, tag="pe04-gap")
    # PE-03: run 1..16, gap 1..16
    for _ in range(3000):
        for _ in range(random.randint(1, 16)):
            w = random.choice(EXTREMES + [random.randint(-128, 127)])
            a = random.choice(EXTREMES + [random.randint(-128, 127)])
            await tb.cycle(1, w, a, 1, "pe03-run")
        await tb.gap(random.randint(1, 16), garbage=True, tag="pe05-gap")
    finish(tb, "PE-03/04/05")


@cocotb.test()
async def pe06_pe07_reset(dut):
    """PE-06/07: gia tri sau reset; reset bat dong bo giua cycle, du 8 to hop COV-06."""
    tb = await start(dut)
    await tb.cycle(0, 0, 0, 1, "pe06-idle")
    # PE-06a: reset khi chua co giao dich
    await tb.reset(2)
    await tb.cycle(1, 9, 9, 1, "pe06-first-after-reset")
    # PE-06b/PE-07: quet 8 to hop (valid_in luc reset, valid_out, data_out==0)
    for vin_at_reset in (0, 1):
        for vout in (0, 1):
            for dzero in (True, False):
                # chuan bi trang thai truoc reset
                p = (0, 7) if dzero else (6, 7)       # tich 0 hoac 42
                await tb.cycle(1, p[0], p[1], 1, "prep-txn")
                if vout == 0:
                    await tb.cycle(0, 3, 3, 1, "prep-gap")     # valid_out=0, data giu nguyen
                # luc nay: valid_out=vout, data_out zero/non-zero tuy dzero
                await tb.cycle(vin_at_reset, 11, 13, 0, f"pe07 v_in={vin_at_reset} v_out={vout} z={dzero}")
                # giu reset them 2 cycle voi valid_in=1 (khong giao dich nao lot qua)
                for _ in range(2):
                    await tb.cycle(1, 17, 17, 0, "pe07-hold-reset")
                # nha reset roi gui giao dich dau tien
                await tb.cycle(1, -5, 6, 1, "pe07-first-after-reset")
                await tb.gap(1, tag="pe07-gap")
    finish(tb, "PE-06/07")


@cocotb.test()
async def pe08_random_with_reset(dut):
    """PE-08: chay dai, valid/du lieu ngau nhien, reset ngau nhien (giua cycle, nhieu cycle)."""
    tb = await start(dut)
    for _ in range(60000):
        r = random.random()
        if r < 0.01:
            await tb.reset(random.randint(1, 3), valid_during=random.randint(0, 1))
        elif r < 0.45:
            await tb.gap(1)
        else:
            await tb.cycle(1, random.randint(-128, 127), random.randint(-128, 127), 1, "pe08")
    finish(tb, "PE-08")


@cocotb.test()
async def pe09_x_propagation(dut):
    """PE-09: X tren weight/act khi valid_in=0 khong duoc lam ban dau ra; dau ra khong X sau reset."""
    tb = await start(dut, x_inputs=True)
    # sau reset, valid_in=0, X o dau vao: dau ra phai on dinh, khong X
    for _ in range(3):
        tb._drive(0, None, None, 1)
        tb.rst_n = 1
        await RisingEdge(dut.clk)
        tb.m.edge(1, 0, 0, 0)
        await FallingEdge(dut.clk)
        tb.check_outputs("pe09-x-idle")
    # giao dich hop le roi X o gap
    await tb.cycle(1, 12, -9, 1, "pe09-txn")
    for _ in range(3):
        tb._drive(0, None, None, 1)
        await RisingEdge(dut.clk)
        tb.m.edge(1, 0, 0, 0)
        await FallingEdge(dut.clk)
        tb.check_outputs("pe09-x-gap")
    await tb.cycle(1, -128, -128, 1, "pe09-txn2")
    # reset khi dang co X o dau vao
    tb._drive(1, None, None, 1)
    await Timer(1, "ns")
    await tb.cycle(0, 0, 0, 0, "pe09-rst")
    tb._drive(0, None, None, 1)
    finish(tb, "PE-09")


@cocotb.test()
async def zz_report(dut):
    """Bao cao coverage chuc nang va kiem mem (chay cuoi cung)."""
    await Timer(1, "ns")
    ok, txt = COV.report()
    dut._log.info("FUNCTIONAL COVERAGE (cocotb):\n" + txt)
    dut._log.info(f"SVA-04 soft-check violations (data_out khong giu khi valid=0): {len(SOFT_FAILS)}")
    out = os.environ.get("COV_OUT")
    if out:
        with open(out, "w") as f:
            f.write(txt + f"\nSOFT_FAILS={len(SOFT_FAILS)}\nALL_COV={'1' if ok else '0'}\n")
    assert ok, "functional coverage chua dat 100%"
    assert len(SOFT_FAILS) == 0, f"SVA-04 mem: {SOFT_FAILS[:3]}"
