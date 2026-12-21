"""Testbench cocotb cho `adder_tree` -- thuc hien docs/vplan_adder_tree.md (TREE-01..10).
Quy uoc lay mau: moi cycle bat dau o canh XUONG clk; lai dau vao; 1 ns sau kiem tra duong to hop
(dau ra van la trang thai cu); canh len; model.edge; canh xuong; so sanh toan bo trang thai.
Wrapper: pe_flat[(8i+j)*16 +: 16], tree_flat[20j +: 20], stg1_flat (17 bit), stg2_flat (18 bit), v1, v2.
"""
import os, random, sys
import numpy as np
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotb.types import LogicArray

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "model"))
from adder_tree_model import TreeModel  # noqa: E402

SEED = int(os.environ.get("SEED", "12345"))
PORT_ONLY = os.environ.get("PORT_ONLY") == "1"
N = 8


def s(x, bits):                      # unsigned -> signed
    x &= (1 << bits) - 1
    return x - (1 << bits) if x >> (bits - 1) else x


def pack_pe(pe):
    return int.from_bytes((np.asarray(pe, dtype=np.int64).reshape(-1) & 0xFFFF).astype("<u2").tobytes(), "little")


def lenbin(n):
    return "1" if n == 1 else "2" if n == 2 else "3-8" if n <= 8 else ">8"


def cls(v):
    if v >= 131000: return 0
    if v > 1000: return 1
    if v > 0: return 2
    if v == 0: return 3
    if v > -1000: return 4
    if v > -130000: return 5
    return 6


class Cov:
    def __init__(self):
        self.iso = np.zeros(64, dtype=bool)                     # COV-T1
        self.cls = np.zeros((7, 8), dtype=bool)                 # COV-T2
        self.w = set()                                          # COV-T3
        self.run, self.gap, self._run, self._gap = set(), set(), 0, 0   # COV-T4
        self.rst = set()                                        # COV-T5
        self.first = 0                                          # COV-T6

    def txn(self, pe, sums, s1, s2):
        nz = np.argwhere(pe != 0)
        if len(nz) == 1:
            self.iso[nz[0][0] * 8 + nz[0][1]] = True
        for j in range(N):
            self.cls[cls(sums[j]), j] = True
        mx1, mn1 = max(max(r) for r in s1), min(min(r) for r in s1)
        mx2, mn2 = max(max(r) for r in s2), min(min(r) for r in s2)
        if mx1 >= 32768: self.w.add("s1+")
        if mn1 <= -32769: self.w.add("s1-")
        if mx2 >= 65536: self.w.add("s2+")
        if mn2 <= -65537: self.w.add("s2-")

    def vseq(self, v):
        if v:
            if self._gap: self.gap.add(lenbin(self._gap)); self._gap = 0
            self._run += 1
        else:
            if self._run: self.run.add(lenbin(self._run)); self._run = 0
            self._gap += 1

    def report(self):
        items = [("COV-T1 co lap tung lane", int(self.iso.sum()), 64),
                 ("COV-T2 lop ket qua x cot", int(self.cls.sum()), 56),
                 ("COV-T3 bien do rong tang", len(self.w), 4),
                 ("COV-T4 run length", len(self.run), 4), ("COV-T4 gap length", len(self.gap), 4),
                 ("COV-T5 trang thai khi reset", len(self.rst), 8),
                 ("COV-T6 giao dich ngay sau reset", self.first, 1)]
        ok, lines = True, []
        for n, g, t in items:
            ok &= g >= t
            lines.append(f"  {n:34s} {g}/{t} {'OK' if g >= t else 'MISS'}")
        return ok, "\n".join(lines)


COV = Cov()
SOFT = []          # lech o trang thai 'chua co giao dich ke tu reset' (spec im lang, Q-TREE-01)


class TB:
    def __init__(self, dut):
        self.dut, self.m, self.errors, self.rst_n, self.cycles = dut, TreeModel(), 0, 1, 0
        self.pend_first = False

    def fail(self, msg):
        self.errors += 1
        self.dut._log.error(msg)
        if self.errors > 20:
            raise AssertionError("qua nhieu loi")

    def _drive(self, v, pe, rst_n):
        d = self.dut
        d.pe_valid_in.value = v
        d.pe_flat.value = pack_pe(pe) if pe is not None else LogicArray("X" * 1024)
        d.rst_n.value = rst_n

    def read(self):
        d = self.dut
        return d.tree_out_valid.value, d.tree_flat.value, d.stg1_flat.value, d.stg2_flat.value, d.v1.value, d.v2.value

    def check(self, tag, comb=False):
        """So sanh TOAN BO trang thai (cong ra + tung tang) voi model."""
        vo, tf, s1f, s2f, v1, v2 = self.read()
        for nm, x in (("tree_out_valid", vo), ("tree_out", tf), ("valid_stg1", v1), ("valid_stg2", v2),
                      ("stg1", s1f), ("stg2", s2f)):
            if not x.is_resolvable:
                self.fail(f"[{tag}] {nm} la X/Z"); return
        m = self.m
        if int(vo) != m.vout or int(v1) != m.v1 or int(v2) != m.v2:
            self.fail(f"[{tag}] valid: out={int(vo)} v1={int(v1)} v2={int(v2)} model {m.vout} {m.v1} {m.v2}"); return
        tfi, a1, a2 = tf.to_unsigned(), s1f.to_unsigned(), s2f.to_unsigned()
        got_o = [s(tfi >> (20 * j), 20) for j in range(N)]
        got_1 = [[s(a1 >> (17 * (8 * k + j)), 17) for j in range(N)] for k in range(4)]
        got_2 = [[s(a2 >> (18 * (8 * k + j)), 18) for j in range(N)] for k in range(2)]
        checks = [("tree_out", got_o, m.out, m.freshO)]
        if not PORT_ONLY:            # PORT_ONLY=1: chi nhin cong ra (de do phan 'quan sat duoc' o ranh gioi module)
            checks += [("stg1", got_1, m.s1, m.fresh1), ("stg2", got_2, m.s2, m.fresh2)]
        for nm, got, exp, fresh in checks:
            if got != exp:
                if fresh:
                    SOFT.append((tag, nm))
                else:
                    self.fail(f"[{tag}{'/comb' if comb else ''}] {nm} sai: {got} model {exp}")
                return

    def cov_rst(self):
        COV.rst.add((self.m.v1, self.m.v2, self.m.vout))

    async def cycle(self, v, pe, rst_n=1, tag=""):
        d = self.dut
        if rst_n == 0 and self.rst_n == 1:
            self.cov_rst()
            self.m.reset()
            self._drive(v, pe, 0)
            await Timer(1, "ns")                      # SVA-T5: ve 0 ngay, truoc canh len
            self.check(tag + "/rst-async", comb=True)
            self.rst_n = 0
            await RisingEdge(d.clk); await FallingEdge(d.clk)
            self.check(tag + "/rst"); self.cycles += 1
            return
        self._drive(v, pe, rst_n)
        if rst_n == 1 and self.rst_n == 0:
            self.rst_n = 1; self.pend_first = True
        await Timer(1, "ns")
        self.check(tag, comb=True)                    # TREE-09: dau ra van la trang thai cu
        await RisingEdge(d.clk)
        zp = pe if pe is not None else np.zeros((N, N), dtype=np.int64)
        self.m.edge(rst_n, v, zp.tolist())
        await FallingEdge(d.clk)
        self.cycles += 1
        if rst_n == 1:
            COV.vseq(v)
            if v and pe is not None:
                COV.txn(pe, [sum(int(pe[i][j]) for i in range(N)) for j in range(N)], self.m.s1, self.m.s2)
                if self.pend_first: COV.first += 1
            self.pend_first = False
        self.check(tag)

    async def gap(self, rng, n, tag="gap"):
        for _ in range(n):
            await self.cycle(0, rand_pe(rng, mode=0) if rng.random() < 0.8 else None if os.environ.get("X_GAP") else rand_pe(rng), 1, tag)

    async def reset(self, rng, n, valid_during=0):
        for _ in range(n):
            await self.cycle(valid_during, rand_pe(rng), 0, "reset")
        # nha reset o cycle tiep theo (khong valid)

    async def idle(self, n=1):
        for _ in range(n):
            await self.cycle(0, np.zeros((N, N), dtype=np.int64), 1, "idle")


def rand_pe(rng, mode=None):
    """mode 0: toan dai INT16; 1: dai PE co thien lech cuc tri; None: tron 50/50."""
    if mode is None: mode = rng.randint(0, 1)
    if mode == 0:
        return np.array([[rng.randint(-32768, 32767) for _ in range(N)] for _ in range(N)], dtype=np.int64)
    ext = [-16256, 16384, 0, 1, -1, 16383, -16255, 255, -256]
    return np.array([[rng.choice(ext) if rng.random() < 0.4 else rng.randint(-16256, 16384) for _ in range(N)]
                     for _ in range(N)], dtype=np.int64)


async def start(dut, x_inputs=False):
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    rng = random.Random(SEED)
    tb = TB(dut)
    dut.rst_n.value = 0
    dut.pe_valid_in.value = 0
    dut.pe_flat.value = LogicArray("X" * 1024) if x_inputs else 0
    await FallingEdge(dut.clk)
    await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    tb.m.reset(); tb.rst_n = 0
    return tb, rng


def finish(tb, name):
    assert tb.errors == 0, f"{name}: {tb.errors} loi"


async def release(tb, rng):
    """Nha reset va chay 1 cycle idle."""
    await tb.cycle(0, np.zeros((N, N), dtype=np.int64), 1, "release")


@cocotb.test()
async def tree01_fingerprint(dut):
    """TREE-01: gia tri khac nhau cho tung (i,j), mot xung; kiem tra ca 3 tang."""
    tb, rng = await start(dut)
    await release(tb, rng)
    pe = np.array([[(8 * i + j + 1) * (-1) ** (i + j) * 37 for j in range(N)] for i in range(N)], dtype=np.int64)
    await tb.cycle(1, pe, 1, "tree01")
    await tb.gap(rng, 4)
    pe2 = np.array([[(j + 1) * 1000 - i * 17 for j in range(N)] for i in range(N)], dtype=np.int64)
    await tb.cycle(1, pe2, 1, "tree01b")
    await tb.cycle(1, pe, 1, "tree01c")
    await tb.gap(rng, 4)
    finish(tb, "TREE-01")


@cocotb.test()
async def tree02_isolation(dut):
    """TREE-02: one-hot lane (i,j): chi cot j doi; bat thieu hang / lan cot."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for p in range(64):
        pe = np.zeros((N, N), dtype=np.int64)
        pe[p // 8][p % 8] = ((p * 131) % 30000 + 1) * (-1 if p % 2 else 1)
        await tb.cycle(1, pe, 1, f"tree02 lane[{p // 8}][{p % 8}]")
    await tb.gap(rng, 4)
    # moi hang mot he so rieng trong tung cot: bat trung/thieu hang (cong giao hoan nen chi bat trung/thieu)
    for j in range(N):
        pe = np.zeros((N, N), dtype=np.int64)
        for i in range(N):
            pe[i][j] = 1 << (i + 2)                      # 4..512, tong = 1020: moi hang mot bit rieng
        await tb.cycle(1, pe, 1, f"tree02 col {j} bit-per-row")
    await tb.gap(rng, 4)
    finish(tb, "TREE-02")


@cocotb.test()
async def tree03_extremes(dut):
    """TREE-03: cuc tri so hoc, dung tung muc rong bit cua cac tang."""
    tb, rng = await start(dut)
    await release(tb, rng)
    full = lambda v: np.full((N, N), v, dtype=np.int64)
    cases = [("all+16384 (131072)", full(16384)), ("all-16256", full(-16256)),
             ("all+16383", full(16383)), ("all 1", full(1)), ("all -1", full(-1)), ("all 0", full(0))]
    top_half = full(0); top_half[:4, :] = 16384
    bot_half = full(0); bot_half[4:, :] = 16384
    pair = full(0); pair[0, :] = 16384; pair[1, :] = 16384
    cases += [("tang2=65536 (nua tren)", top_half), ("tang2=65536 (nua duoi)", bot_half), ("tang1=32768", pair)]
    neg_pair = full(0); neg_pair[6, :] = -16256; neg_pair[7, :] = -16256
    cases += [("tang1=-32512", neg_pair)]
    cases += [("INT16 all+32767", full(32767)), ("INT16 all-32768", full(-32768))]
    alt = np.array([[32767 if (i + j) % 2 == 0 else -32768 for j in range(N)] for i in range(N)], dtype=np.int64)
    alt2 = np.array([[32767 if i % 2 == 0 else -32768 for j in range(N)] for i in range(N)], dtype=np.int64)
    cases += [("INT16 xen ke o-co", alt), ("INT16 xen ke hang", alt2)]
    for k in range(4):                                     # tang1 -65536 / +65534 tung cap
        e = full(0); e[2 * k, :] = -32768; e[2 * k + 1, :] = -32768
        cases.append((f"tang1[{k}]=-65536", e))
        e = full(0); e[2 * k, :] = 32767; e[2 * k + 1, :] = 32767
        cases.append((f"tang1[{k}]=+65534", e))
    for h in range(2):
        e = full(0); e[4 * h:4 * h + 4, :] = -32768
        cases.append((f"tang2[{h}]=-131072", e))
        e = full(0); e[4 * h:4 * h + 4, :] = 32767
        cases.append((f"tang2[{h}]=+131068", e))
    for name, pe in cases:
        await tb.cycle(1, pe, 1, "tree03 " + name)
        await tb.idle(1)
    # moi cot mot mau khac nhau (doc lap giua cac cot)
    mix = np.zeros((N, N), dtype=np.int64)
    for j in range(N):
        mix[:, j] = [16384, 16384, -16256, 16384, 0, 1, -1, 16384][::1] if j % 2 else [-16256] * 8
    await tb.cycle(1, mix, 1, "tree03 mix")
    # tong quanh 0, +-1 va qua bien dau o tung cot
    near = np.zeros((N, N), dtype=np.int64)
    for j in range(N):
        near[0, j] = [1, -1, 0, 2, -2, 3, -3, 16384][j]
        near[1, j] = [-1, 1, 0, -1, 1, -4, 4, -16384][j]
    await tb.cycle(1, near, 1, "tree03 quanh 0")
    await tb.gap(rng, 4)
    finish(tb, "TREE-03")


@cocotb.test()
async def tree04_random_stream(dut):
    """TREE-04: valid moi cycle, du lieu ngau nhien."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for _ in range(30000):
        await tb.cycle(1, rand_pe(rng), 1, "tree04")
    await tb.gap(rng, 4)
    finish(tb, "TREE-04")


@cocotb.test()
async def tree05_06_valid_patterns(dut):
    """TREE-05/06: xung don, gap 1..4, run dai, rac khi valid=0; kiem giu du lieu tung tang moi cycle."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for gap in [1, 1, 2, 3, 4, 5, 9]:                      # xung don voi khoang trong khac nhau
        await tb.cycle(1, rand_pe(rng), 1, "tree05-pulse")
        await tb.gap(rng, gap, "tree05-gap")
    for _ in range(2500):
        for _ in range(rng.randint(1, 12)):
            await tb.cycle(1, rand_pe(rng), 1, "tree05-run")
        await tb.gap(rng, rng.randint(1, 12), "tree05-gap")
    finish(tb, "TREE-05/06")


@cocotb.test()
async def tree07_reset(dut):
    """TREE-07: reset async giua cycle voi du lieu o moi tang; du 8 to hop (v1,v2,vout)."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for n_before in range(0, 6):                           # n giao dich lien tiep truoc reset
        for gap_before in range(0, 4):
            for _ in range(n_before):
                await tb.cycle(1, rand_pe(rng), 1, "prep")
            for _ in range(gap_before):
                await tb.cycle(0, rand_pe(rng), 1, "prep-gap")
            await tb.cycle(rng.randint(0, 1), rand_pe(rng), 0, f"tree07 n={n_before} g={gap_before}")
            for _ in range(rng.randint(0, 2)):
                await tb.cycle(1, rand_pe(rng), 0, "tree07-hold-reset")
            await tb.cycle(1, rand_pe(rng), 1, "tree07-first-after-reset")
            await tb.gap(rng, 4, "tree07-drain")
    finish(tb, "TREE-07")


@cocotb.test()
async def tree08_x(dut):
    """TREE-08 (Icarus): X tren pe_in khi valid=0 khong lam ban tang nao; reset khi pe_in la X."""
    tb, rng = await start(dut, x_inputs=True)
    for _ in range(3):
        await tb.cycle(0, None, 1, "x-idle")
    await tb.cycle(1, rand_pe(rng), 1, "x-txn")
    for _ in range(5):
        await tb.cycle(0, None, 1, "x-gap")
    await tb.cycle(1, rand_pe(rng), 1, "x-txn2")
    await tb.cycle(0, None, 1, "x-gap2")
    await tb.cycle(1, rand_pe(rng), 1, "x-txn3")
    await tb.cycle(0, None, 1, "x-gap3")
    await tb.cycle(1, None, 0, "x-rst")
    await tb.cycle(0, None, 1, "x-after")
    await tb.gap(rng, 3, "x-drain")
    finish(tb, "TREE-08")


@cocotb.test()
async def tree10_random_with_reset(dut):
    """TREE-10: dai, valid/du lieu/reset ngau nhien."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for _ in range(40000):
        r = rng.random()
        if r < 0.01:
            await tb.reset(rng, rng.randint(1, 3), valid_during=rng.randint(0, 1))
            await release(tb, rng)
        elif r < 0.45:
            await tb.cycle(0, rand_pe(rng), 1, "tree10-gap")
        else:
            await tb.cycle(1, rand_pe(rng), 1, "tree10")
    finish(tb, "TREE-10")


@cocotb.test()
async def zz_report(dut):
    await Timer(1, "ns")
    ok, txt = COV.report()
    dut._log.info("FUNCTIONAL COVERAGE (cocotb):\n" + txt)
    dut._log.info(f"kiem mem (trang thai 'chua co giao dich ke tu reset'): {len(SOFT)} lech")
    out = os.environ.get("COV_OUT")
    if out:
        with open(out, "w") as f:
            f.write(txt + f"\nSOFT={len(SOFT)}\nALL_COV={'1' if ok else '0'}\n")
    assert ok, "functional coverage chua dat 100%"
    assert len(SOFT) == 0, f"kiem mem: {SOFT[:3]}"
