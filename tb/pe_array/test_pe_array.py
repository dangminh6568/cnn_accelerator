"""Testbench cocotb cho module `pe_array` -- thuc hien vplan_pe_array.md (PEA-01..PEA-11).

Quy uoc lay mau (vplan muc 6): moi cycle bat dau o canh XUONG clk:
  1. doc dau ra (ket qua cua canh len vua qua) -> so voi model
  2. lai dau vao moi (va rst_n, neu can) -> canh len ke tiep se lay mau
Ha rst_n o canh xuong = reset bat dong bo, giua cycle (khong trung canh len).

Giao dien qua wrapper pe_array_wrap (cong flat, lane 0 o bit thap nhat):
  act_flat[8i +: 8], weight_flat[(8i+j)*8 +: 8], product_flat[(8i+j)*16 +: 16], pe_valids[8i+j]
"""
import os
import random
import sys

import numpy as np
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotb.types import LogicArray

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "model"))
from pe_array_model import PEArrayModel  # noqa: E402

SEED = int(os.environ.get("SEED", "12345"))
EXTREMES = [-128, -127, -2, -1, 0, 1, 2, 126, 127]
N = 8

# ---- lop gia tri 7 bin (nhu COV-01 cua pe), tra bang LUT theo (v + 128) ----
C7_LUT = np.zeros(256, dtype=np.int64)
for _v in range(-128, 128):
    if _v == -128: c = 0
    elif _v <= -2: c = 1
    elif _v == -1: c = 2
    elif _v == 0: c = 3
    elif _v == 1: c = 4
    elif _v <= 126: c = 5
    else: c = 6
    C7_LUT[_v + 128] = c
PE_IDX = np.arange(64)


def lenbin(n):
    return "1" if n == 1 else "2" if n == 2 else "3-8" if n <= 8 else ">8"


class FastModel:
    """Model nhanh (numpy) cung cong thuc voi PEArrayModel; duoc doi chieu voi no o pea00."""
    def __init__(self):
        self.prod = np.zeros((N, N), dtype=np.int64)
        self.valid = 0

    def async_reset(self):
        self.prod[:] = 0
        self.valid = 0

    def edge(self, rst_n, valid_in, act, w):
        if not rst_n:
            self.async_reset(); return
        self.valid = 1 if valid_in else 0
        if valid_in:
            self.prod = act[:, None] * w          # broadcast theo hang

    def flat(self):
        return int.from_bytes(self.prod.astype("<i2").tobytes(), "little")


def pack_act(a):
    return int.from_bytes((a.astype(np.int64) & 0xFF).astype(np.uint8).tobytes(), "little")


def pack_w(w):
    return int.from_bytes((w.reshape(-1).astype(np.int64) & 0xFF).astype(np.uint8).tobytes(), "little")


# --------------------------------------------------------------------------- coverage
class Cov:
    def __init__(self):
        self.pe_active = np.zeros(64, dtype=bool)               # COV-A1
        self.cross = np.zeros((64, 7, 7), dtype=bool)           # COV-A2
        self.iso_pe = np.zeros(64, dtype=bool)                  # COV-A3a
        self.iso_row = np.zeros(8, dtype=bool)                  # COV-A3b
        self.run = set(); self.gap = set()                      # COV-A4, A5
        self.rst = set()                                        # COV-A6
        self.first_after_rst = 0                                # COV-A7
        self._run = 0; self._gap = 0

    def txn(self, a, w):
        aw = np.broadcast_to(a[:, None], (N, N))
        nz = (aw != 0) & (w != 0)
        self.pe_active |= nz.reshape(-1)
        cw = C7_LUT[(w + 128).reshape(-1)]
        ca = C7_LUT[(aw + 128).reshape(-1)]
        self.cross[PE_IDX, cw, ca] = True
        nzw = (w != 0)
        if nzw.sum() == 1 and (a != 0).all():
            self.iso_pe[int(np.argmax(nzw.reshape(-1)))] = True
        if (a != 0).sum() == 1 and (w != 0).all():
            self.iso_row[int(np.argmax(a != 0))] = True

    def valid_seq(self, v):
        if v:
            if self._gap: self.gap.add(lenbin(self._gap)); self._gap = 0
            self._run += 1
        else:
            if self._run: self.run.add(lenbin(self._run)); self._run = 0
            self._gap += 1

    def report(self):
        items = [
            ("COV-A1 PE co giao dich act!=0,w!=0", int(self.pe_active.sum()), 64),
            ("COV-A2 per-PE cross class (64x49)", int(self.cross.sum()), 64 * 49),
            ("COV-A3a co lap tung PE", int(self.iso_pe.sum()), 64),
            ("COV-A3b co lap tung hang", int(self.iso_row.sum()), 8),
            ("COV-A4 run length", len(self.run), 4),
            ("COV-A5 gap length", len(self.gap), 4),
            ("COV-A6 reset state", len(self.rst), 8),
            ("COV-A7 first txn after reset", self.first_after_rst, 1),
        ]
        ok = True
        lines = []
        for n, got, tot in items:
            ok &= got >= tot
            lines.append(f"  {n:38s} {got}/{tot} {'OK' if got >= tot else 'MISS'}")
        return ok, "\n".join(lines)


COV = Cov()
SOFT_FAILS = []          # kiem mem "giu gia tri khi valid_in=0"


# --------------------------------------------------------------------------- TB
class TB:
    def __init__(self, dut):
        self.dut = dut
        self.m = FastModel()
        self.errors = 0
        self.rst_n = 1
        self.last_valid_out = 0
        self.last_any_nz = False
        self.after_rst_pending = False
        self.cycles = 0

    def fail(self, msg):
        self.errors += 1
        self.dut._log.error(msg)
        if self.errors > 20:
            raise AssertionError("qua nhieu loi, dung")

    def _drive(self, valid, a, w, rst_n):
        d = self.dut
        d.valid_in.value = valid
        d.act_flat.value = pack_act(a) if a is not None else LogicArray("X" * 64)
        d.weight_flat.value = pack_w(w) if w is not None else LogicArray("X" * 512)
        d.rst_n.value = rst_n

    def _read(self):
        d = self.dut
        return d.valid_out.value, d.product_flat.value, d.pe_valids.value

    def _lane_diff(self, got, exp):
        out = []
        for k in range(64):
            g = (got >> (16 * k)) & 0xFFFF
            e = (exp >> (16 * k)) & 0xFFFF
            if g != e:
                gs = g - 65536 if g & 0x8000 else g
                es = e - 65536 if e & 0x8000 else e
                out.append(f"[{k // 8}][{k % 8}]={gs} exp {es}")
                if len(out) >= 4: break
        return ", ".join(out)

    def check_outputs(self, tag):
        vo, pf, pv = self._read()
        # SVA-A6/PEA-11: khong X/Z
        for nm, x in (("valid_out", vo), ("product_flat", pf), ("pe_valids", pv)):
            if not x.is_resolvable:
                self.fail(f"[{tag}] {nm} la X/Z"); return
        v = int(vo)
        pfi = pf.to_unsigned()
        pvi = pv.to_unsigned()
        exp = self.m.flat()
        if v != self.m.valid:
            self.fail(f"[{tag}] valid_out={v}, model={self.m.valid}")
        elif self.m.valid and pfi != exp:
            self.fail(f"[{tag}] product sai: {self._lane_diff(pfi, exp)}")
        elif not self.m.valid and pfi != exp:
            SOFT_FAILS.append((tag, self._lane_diff(pfi, exp)))
        # PEA-07 (Muc 6.6): moi PE cung valid voi mang
        if pvi != (((1 << 64) - 1) if v else 0):
            self.fail(f"[{tag}] pe_valids={pvi:016x} khac valid_out={v}")
        self.last_valid_out = v
        self.last_any_nz = bool(pfi != 0)

    def cov_rst(self, valid_in_now):
        COV.rst.add((int(valid_in_now), self.last_valid_out, self.last_any_nz))

    async def cycle(self, valid, a, w, rst_n=1, tag=""):
        """Chay 1 cycle. Goi tai canh xuong clk. a, w la numpy int (8,) va (8,8), hoac None = X."""
        d = self.dut
        if rst_n == 0 and self.rst_n == 1:
            self.cov_rst(valid)
            self.m.async_reset()
            self._drive(valid, a, w, 0)
            await Timer(1, "ns")                 # SVA-A5: ve 0 ngay (truoc canh len)
            vo, pf, pv = self._read()
            ok = vo.is_resolvable and pf.is_resolvable and pv.is_resolvable
            if not (ok and int(vo) == 0 and pf.to_unsigned() == 0 and pv.to_unsigned() == 0):
                nz = "" if not ok else f" valid={int(vo)} lanes!=0: {self._lane_diff(pf.to_unsigned(), 0)}"
                self.fail(f"[{tag}] reset bat dong bo: dau ra khong ve 0 ngay.{nz}")
            self.rst_n = 0
            await RisingEdge(d.clk)
            await FallingEdge(d.clk)
            self.check_outputs(tag + "/rst")
            self.cycles += 1
            return
        self._drive(valid, a, w, rst_n)
        if rst_n == 1 and self.rst_n == 0:
            self.rst_n = 1
            self.after_rst_pending = True
        # Khong co duong to hop vao->ra: sau khi doi dau vao (canh xuong), dau ra van la trang thai cu cho
        # den canh len. Neu thieu kiem nay, valid_out to hop (= valid_in) trung khit valid_out tre 1 cycle
        # tai diem lay mau o canh xuong sau canh len, va scoreboard khong thay.
        await Timer(1, "ns")
        self.check_outputs(tag + "/comb")
        await RisingEdge(d.clk)
        za = a if a is not None else np.zeros(N, dtype=np.int64)
        zw = w if w is not None else np.zeros((N, N), dtype=np.int64)
        self.m.edge(rst_n, valid, za, zw)
        await FallingEdge(d.clk)
        if rst_n == 0:
            self.rst_n = 0
        if valid and rst_n and a is not None and w is not None:
            COV.txn(a, w)
            if self.after_rst_pending:
                COV.first_after_rst += 1
        if rst_n:
            COV.valid_seq(valid)
            self.after_rst_pending = False
        self.check_outputs(tag)
        self.cycles += 1

    def rand_all(self, rng):
        a = np.array([rng.choice(EXTREMES) if rng.random() < 0.3 else rng.randint(-128, 127) for _ in range(N)], dtype=np.int64)
        w = np.array([[rng.choice(EXTREMES) if rng.random() < 0.3 else rng.randint(-128, 127) for _ in range(N)] for _ in range(N)], dtype=np.int64)
        return a, w

    async def gap(self, rng, n=1, tag="gap"):
        for _ in range(n):
            a, w = self.rand_all(rng)
            await self.cycle(0, a, w, 1, tag)

    async def reset(self, rng, n=2, valid_during=0):
        for _ in range(n):
            a, w = self.rand_all(rng)
            await self.cycle(valid_during, a, w, 0, "reset")


async def start(dut, x_inputs=False):
    random.seed(SEED)
    rng = random.Random(SEED)
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    tb = TB(dut)
    dut.rst_n.value = 0
    dut.valid_in.value = 0
    if x_inputs:
        dut.act_flat.value = LogicArray("X" * 64)
        dut.weight_flat.value = LogicArray("X" * 512)
    else:
        dut.act_flat.value = 0
        dut.weight_flat.value = 0
    await Timer(1, "ns")
    await FallingEdge(dut.clk)
    tb.rst_n = 0
    tb.m.async_reset()
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    tb.check_outputs("init-reset")
    return tb, rng


def finish(tb, name):
    assert tb.errors == 0, f"{name}: {tb.errors} loi"


def fingerprint():
    a = np.array([2 * i + 3 for i in range(N)], dtype=np.int64)
    w = np.array([[8 * i + j + 1 for j in range(N)] for i in range(N)], dtype=np.int64)
    return a, w


# --------------------------------------------------------------------------- tests
@cocotb.test()
async def pea00_model_crosscheck(dut):
    """Doi chieu FastModel (numpy) voi PEArrayModel da tu kiem: hai cai dat doc lap phai khop tung cycle."""
    rng = random.Random(SEED + 1)
    fm, sm = FastModel(), PEArrayModel()
    for n in range(5000):
        rst = 0 if rng.random() < 0.03 else 1
        v = 1 if rng.random() < 0.6 else 0
        a = np.array([rng.randint(-128, 127) for _ in range(N)], dtype=np.int64)
        w = np.array([[rng.randint(-128, 127) for _ in range(N)] for _ in range(N)], dtype=np.int64)
        fm.edge(rst, v, a, w)
        sm.edge(rst, v, a.tolist(), w.tolist())
        assert fm.valid == sm.valid and fm.flat() == sm.flat(), f"FastModel lech PEArrayModel tai {n}"
    dut._log.info("FastModel == PEArrayModel tren 5000 cycle (co reset)")


@cocotb.test()
async def pea01_fingerprint(dut):
    """PEA-01: dau van tay -- moi PE mot tich khac nhau, tre 1 cycle."""
    tb, rng = await start(dut)
    a, w = fingerprint()
    await tb.cycle(0, a * 0, w * 0, 1, "pea01-idle")
    await tb.cycle(1, a, w, 1, "pea01 fingerprint")
    await tb.gap(rng, 2, "pea01-gap")
    await tb.cycle(1, -a, w, 1, "pea01 neg act")
    await tb.cycle(1, a, -w, 1, "pea01 neg w")
    await tb.gap(rng, 2, "pea01-gap")
    finish(tb, "PEA-01")


@cocotb.test()
async def pea02_03_isolation(dut):
    """PEA-02/03: co lap tung PE (one-hot weight) va tung hang (one-hot act)."""
    tb, rng = await start(dut)
    for p in range(64):
        a = np.array([2 * i + 3 for i in range(N)], dtype=np.int64)
        w = np.zeros((N, N), dtype=np.int64)
        w[p // 8, p % 8] = ((p * 3) % 101 + 1) * (-1 if p % 2 else 1)
        await tb.cycle(1, a, w, 1, f"pea02 PE[{p // 8}][{p % 8}]")
    await tb.gap(rng, 1)
    for r in range(8):
        a = np.zeros(N, dtype=np.int64)
        a[r] = -(r + 5) if r % 2 else (r + 5)
        w = np.array([[((8 * i + j) * 7 % 100 + 1) * (-1 if (8 * i + j) % 3 == 0 else 1) for j in range(N)] for i in range(N)], dtype=np.int64)
        await tb.cycle(1, a, w, 1, f"pea03 row {r}")
    await tb.gap(rng, 2)
    finish(tb, "PEA-02/03")


@cocotb.test()
async def pea04_exhaustive(dut):
    """PEA-04: vet can DONG THOI moi PE: 65 536 cycle, moi PE thay du 65 536 cap, 64 PE khac nhau moi cycle."""
    tb, rng = await start(dut)
    C = (37 * np.arange(N)).astype(np.int64)
    D = (11 * np.arange(N)[:, None] + 29 * np.arange(N)[None, :] + 5).astype(np.int64)
    await tb.cycle(0, np.zeros(N, dtype=np.int64), np.zeros((N, N), dtype=np.int64), 1, "pea04-idle")
    # cuc tri dat ten truoc (log de doc)
    for av, wv in [(-128, -128), (-128, 127), (127, 127), (0, 0), (1, -1), (-1, -1), (127, -128)]:
        await tb.cycle(1, np.full(N, av, dtype=np.int64), np.full((N, N), wv, dtype=np.int64), 1, f"pea04 corner {av}*{wv}")
    for n in range(65536):
        hi, lo = n >> 8, n & 255
        a = ((((hi + C) & 255) + 128) & 255) - 128
        w = ((((lo + D) & 255) + 128) & 255) - 128
        await tb.cycle(1, a, w, 1, "pea04")
    await tb.gap(rng, 2)
    finish(tb, "PEA-04")


@cocotb.test()
async def pea05_06_07_random_valid(dut):
    """PEA-05/06/07: valid ngau nhien co gap + rac khi valid=0; xung don le; moi PE cung valid."""
    tb, rng = await start(dut)
    for gap in [1, 1, 2, 3, 8, 9, 20]:
        a, w = tb.rand_all(rng)
        await tb.cycle(1, a, w, 1, "pea06-pulse")
        await tb.gap(rng, gap, "pea06-gap")
    for _ in range(2500):
        for _ in range(rng.randint(1, 16)):
            a, w = tb.rand_all(rng)
            await tb.cycle(1, a, w, 1, "pea05-run")
        await tb.gap(rng, rng.randint(1, 16), "pea05-gap")
    finish(tb, "PEA-05/06/07")


@cocotb.test()
async def pea08_reset(dut):
    """PEA-08: reset bat dong bo giua cycle lan toi MOI PE; du 8 to hop COV-A6; lane != 0 truoc reset."""
    tb, rng = await start(dut)
    await tb.cycle(0, np.zeros(N, dtype=np.int64), np.zeros((N, N), dtype=np.int64), 1, "pea08-idle")
    # reset khi chua co giao dich
    await tb.reset(rng, 2)
    a, w = tb.rand_all(rng)
    await tb.cycle(1, a, w, 1, "pea08-first-after-reset")
    for vin_at_reset in (0, 1):
        for vout in (0, 1):
            for nonzero in (False, True):
                if nonzero:
                    a = np.array([i + 2 for i in range(N)], dtype=np.int64)       # moi lane != 0
                else:
                    a = np.zeros(N, dtype=np.int64)                                # moi lane = 0
                w = np.array([[(8 * i + j) % 50 + 1 for j in range(N)] for i in range(N)], dtype=np.int64)
                await tb.cycle(1, a, w, 1, "prep-txn")
                if vout == 0:
                    ga, gw = tb.rand_all(rng)
                    await tb.cycle(0, ga, gw, 1, "prep-gap")
                ga, gw = tb.rand_all(rng)
                await tb.cycle(vin_at_reset, ga, gw, 0, f"pea08 v_in={vin_at_reset} v_out={vout} nz={nonzero}")
                for _ in range(2):
                    ga, gw = tb.rand_all(rng)
                    await tb.cycle(1, ga, gw, 0, "pea08-hold-reset")
                ga, gw = tb.rand_all(rng)
                await tb.cycle(1, ga, gw, 1, "pea08-first-after-reset")
                await tb.gap(rng, 1, "pea08-gap")
    finish(tb, "PEA-08")


@cocotb.test()
async def pea10_random_with_reset(dut):
    """PEA-10: chay dai, valid/du lieu/reset ngau nhien (giua cycle, 1..3 cycle)."""
    tb, rng = await start(dut)
    for _ in range(40000):
        r = rng.random()
        if r < 0.01:
            await tb.reset(rng, rng.randint(1, 3), valid_during=rng.randint(0, 1))
        elif r < 0.45:
            await tb.gap(rng, 1)
        else:
            a, w = tb.rand_all(rng)
            await tb.cycle(1, a, w, 1, "pea10")
    finish(tb, "PEA-10")


@cocotb.test()
async def pea11_x_propagation(dut):
    """PEA-11: X tren act/weight khi valid_in=0 khong duoc lam ban dau ra; dau ra khong X sau reset."""
    tb, rng = await start(dut, x_inputs=True)
    for _ in range(3):                                     # sau reset, valid_in=0, X o dau vao
        await tb.cycle(0, None, None, 1, "pea11-x-idle")
    a, w = tb.rand_all(rng)
    await tb.cycle(1, a, w, 1, "pea11-txn")
    for _ in range(3):
        await tb.cycle(0, None, None, 1, "pea11-x-gap")
    a, w = tb.rand_all(rng)
    await tb.cycle(1, a, w, 1, "pea11-txn2")
    await tb.cycle(0, None, None, 1, "pea11-x-gap2")
    await tb.cycle(1, None, None, 0, "pea11-rst-x")        # reset khi dau vao la X, valid_in=1
    await tb.cycle(0, None, None, 1, "pea11-x-after")
    finish(tb, "PEA-11")


@cocotb.test()
async def zz_report(dut):
    """Bao cao coverage chuc nang va kiem mem (chay cuoi cung)."""
    await Timer(1, "ns")
    ok, txt = COV.report()
    dut._log.info("FUNCTIONAL COVERAGE (cocotb):\n" + txt)
    dut._log.info(f"kiem mem 'giu gia tri khi valid_in=0': {len(SOFT_FAILS)} vi pham")
    out = os.environ.get("COV_OUT")
    if out:
        with open(out, "w") as f:
            f.write(txt + f"\nSOFT_FAILS={len(SOFT_FAILS)}\nALL_COV={'1' if ok else '0'}\n")
    assert ok, "functional coverage chua dat 100%"
    assert len(SOFT_FAILS) == 0, f"kiem mem: {SOFT_FAILS[:3]}"
