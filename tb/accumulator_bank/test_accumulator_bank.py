"""Testbench cocotb cho `accumulator_bank` -- thuc hien docs/vplan_accumulator_bank.md (ACC-01..11).
Quy uoc lay mau: moi cycle bat dau o canh XUONG clk; lai dau vao; 1 ns sau kiem tra duong to hop (dau ra la
trang thai cu); canh len; model.edge; canh xuong; so sanh trang thai.
Wrapper: tree_flat[20j +: 20], acc_flat[32j +: 32], accreg_flat[32j +: 32] (= acc_reg), acc_out_valid.
Phan loai kiem tra:
  CUNG : acc_out_valid; acc_out khi valid=1 (REQ-ACC-02/03); acc_reg theo REQ-ACC-01/04.
  MEM  : acc_out khi valid=0 (spec im lang: giu nguyen?), acc_reg o trang thai 'chua co tap valid nao ke tu reset'
         (spec im lang: Q-ACC-01).
"""
import os, random, sys
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotb.types import LogicArray

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "model"))
from accumulator_bank_model import AccModel  # noqa: E402

SEED = int(os.environ.get("SEED", "12345"))
N = 8
TMAX, TMIN = 131072, -131072          # can spec Muc 4.1: abs(tree_out) <= 131072


def s(x, bits):
    x &= (1 << bits) - 1
    return x - (1 << bits) if x >> (bits - 1) else x


def pack_tree(t):
    v = 0
    for j in range(N):
        v |= (t[j] & 0xFFFFF) << (20 * j)
    return v


def glen(n):
    return "1" if n == 1 else "2" if n == 2 else "3-8" if n <= 8 else "9-72" if n <= 72 else "73-200"


def rcls(v):
    if v >= 26_000_000: return 0
    if v > 1000: return 1
    if v > 0: return 2
    if v == 0: return 3
    if v > -1000: return 4
    if v > -26_000_000: return 5
    return 6


class Cov:
    def __init__(self):
        self.glen = set()                 # C1
        self.fl = set()                   # C2 (first,last) tren cycle valid
        self.cls = [[False] * N for _ in range(7)]   # C3
        self.bub = set()                  # C4 bong bong trong group
        self.rst = set()                  # C5 (acc_out_valid, dang giua group co tong rieng != 0); (1,1) khong the: valid chi len sau tap cuoi
        self.b2b = set()                  # C6 group lien tiep: 'noGap' / 'gap'
        self.first_rst = 0                # C7
        self.iso = [False] * N            # C8 co lap cot

    def report(self):
        items = [("COV-C1 do dai group", len(self.glen), 5), ("COV-C2 (first,last) tren valid", len(self.fl), 4),
                 ("COV-C3 lop ket qua x cot", sum(sum(r) for r in self.cls), 56), ("COV-C4 bong bong (1,2,3+)", len(self.bub), 3),
                 ("COV-C5 trang thai khi reset (3 bin kha thi)", len(self.rst), 3), ("COV-C6 group lien tiep co/khong gap", len(self.b2b), 2),
                 ("COV-C7 tap dau ngay sau reset", self.first_rst, 1), ("COV-C8 co lap tung cot", sum(self.iso), N)]
        ok, lines = True, []
        for n, g, t in items:
            ok &= g >= t
            lines.append(f"  {n:38s} {g}/{t} {'OK' if g >= t else 'MISS'}")
        return ok, "\n".join(lines)


COV = Cov()
SOFT = []


class TB:
    def __init__(self, dut):
        self.dut, self.m, self.errors, self.rst_n = dut, AccModel(), 0, 1
        self.cur_len, self.gap_run, self.in_group, self.last_end = 0, 0, False, None
        self.pend_first = False

    def fail(self, msg):
        self.errors += 1
        self.dut._log.error(msg)
        if self.errors > 20:
            raise AssertionError("qua nhieu loi")

    def _drive(self, v, t, first, last, rst_n):
        d = self.dut
        d.tree_valid_in.value = v
        d.tree_flat.value = pack_tree(t) if t is not None else LogicArray("X" * 160)
        d.first_in.value = first if first is not None else LogicArray("X")
        d.last_in.value = last if last is not None else LogicArray("X")
        d.rst_n.value = rst_n

    def check(self, tag):
        d, m = self.dut, self.m
        vo, af, rf = d.acc_out_valid.value, d.acc_flat.value, d.accreg_flat.value
        for nm, x in (("acc_out_valid", vo), ("acc_out", af), ("acc_reg", rf)):
            if not x.is_resolvable:
                self.fail(f"[{tag}] {nm} la X/Z"); return
        if int(vo) != m.vout:
            self.fail(f"[{tag}] acc_out_valid={int(vo)} model={m.vout}"); return
        a, r = af.to_unsigned(), rf.to_unsigned()
        got_o = [s(a >> (32 * j), 32) for j in range(N)]
        got_r = [s(r >> (32 * j), 32) for j in range(N)]
        if got_o != m.out:
            if m.vout:
                self.fail(f"[{tag}] acc_out sai: {got_o} model {m.out}"); return
            SOFT.append((tag, "acc_out khong giu khi valid=0"))
        if got_r != m.acc:
            if m.fresh_acc:
                SOFT.append((tag, "acc_reg sau reset khac 0"))
            else:
                self.fail(f"[{tag}] acc_reg sai: {got_r} model {m.acc}")

    async def cycle(self, v, t, first, last, rst_n=1, tag=""):
        d, m = self.dut, self.m
        if rst_n == 0 and self.rst_n == 1:
            COV.rst.add((m.vout, int(any(m.acc) and self.in_group)))
            m.reset()
            self.in_group, self.cur_len, self.gap_run, self.last_end = False, 0, 0, None
            self._drive(v, t, first, last, 0)
            await Timer(1, "ns")                         # reset bat dong bo: ve 0 ngay
            self.check(tag + "/rst-async")
            self.rst_n = 0
            await RisingEdge(d.clk); await FallingEdge(d.clk)
            self.check(tag + "/rst")
            return
        self._drive(v, t, first, last, rst_n)
        if rst_n == 1 and self.rst_n == 0:
            self.rst_n = 1; self.pend_first = True
        await Timer(1, "ns")
        self.check(tag + "/comb")                       # khong duong to hop vao->ra
        await RisingEdge(d.clk)
        tt = t if t is not None else [0] * N
        if rst_n and v:
            COV.fl.add((int(bool(first)), int(bool(last))))
            if first:
                if self.last_end is not None:
                    COV.b2b.add("gap" if self.gap_run else "noGap")
                if self.pend_first: COV.first_rst += 1
                self.cur_len, self.in_group = 0, True
            self.cur_len += 1
            if self.gap_run and self.in_group and not first:
                COV.bub.add("1" if self.gap_run == 1 else "2" if self.gap_run == 2 else "3+")
            self.gap_run = 0
            if last:
                COV.glen.add(glen(self.cur_len)); self.in_group = False; self.last_end = True
        elif rst_n:
            self.gap_run += 1
        if rst_n:
            self.pend_first = False if v else self.pend_first
        m.edge(rst_n, v, tt, first, last)
        await FallingEdge(d.clk)
        if rst_n and m.vout:
            for j in range(N):
                COV.cls[rcls(m.out[j])][j] = True
        self.check(tag)

    async def group(self, rng, taps, gaps=None, tag="grp"):
        """Phat 1 group: first o tap dau, last o tap cuoi; bong bong (valid=0, rac) theo `gaps`
        (dict chi so tap -> so cycle bong bong dat TRUOC tap do) hoac ngau nhien neu gaps='rand'."""
        n = len(taps)
        for k, t in enumerate(taps):
            nb = (rng.choice([0, 0, 0, 1, 2, 3]) if gaps == "rand" else (gaps or {}).get(k, 0))
            for _ in range(nb):
                await self.garbage(rng, tag + "-bubble")
            await self.cycle(1, t, 1 if k == 0 else 0, 1 if k == n - 1 else 0, 1, tag)

    async def garbage(self, rng, tag="garbage"):
        await self.cycle(0, rand_tree(rng, 1), rng.randint(0, 1), rng.randint(0, 1), 1, tag)

    async def idle(self, rng, n=1):
        for _ in range(n):
            await self.garbage(rng, "idle")


def rand_tree(rng, mode=None):
    """mode 0: toan dai 20 bit; 1: dai spec co thien lech cuc tri."""
    if mode is None: mode = rng.randint(0, 1)
    if mode == 0:
        return [rng.randint(-524288, 524287) for _ in range(N)]
    ext = [TMAX, TMIN, -130048, 0, 1, -1, 130047, -130047]
    return [rng.choice(ext) if rng.random() < 0.4 else rng.randint(-130048, 131072) for _ in range(N)]


async def start(dut, x_inputs=False):
    cocotb.start_soon(Clock(dut.clk, 10, "ns").start())
    rng = random.Random(SEED)
    tb = TB(dut)
    dut.rst_n.value = 0
    dut.tree_valid_in.value = 0
    dut.tree_flat.value = LogicArray("X" * 160) if x_inputs else 0
    dut.first_in.value = LogicArray("X") if x_inputs else 0
    dut.last_in.value = LogicArray("X") if x_inputs else 0
    await FallingEdge(dut.clk)
    await RisingEdge(dut.clk); await FallingEdge(dut.clk)
    tb.m.reset(); tb.rst_n = 0
    return tb, rng


def finish(tb, name):
    assert tb.errors == 0, f"{name}: {tb.errors} loi"


async def release(tb, rng):
    await tb.cycle(0, [0] * N, 0, 0, 1, "release")


@cocotb.test()
async def acc01_basic(dut):
    """ACC-01: group nhieu tap, gia tri khac nhau moi cot; kiem tra acc_reg tung tap va acc_out."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for n in (2, 3, 5, 9):
        taps = [[(j + 1) * (k + 1) * (-1) ** (j + k) * 101 for j in range(N)] for k in range(n)]
        await tb.group(rng, taps, tag=f"acc01 n={n}")
        await tb.idle(rng, 2)
    finish(tb, "ACC-01")


@cocotb.test()
async def acc02_sign(dut):
    """ACC-02: dau. Cong don am / duong / xen ke; tap am dau tien; tong chuyen am<->duong."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for pat in ([-1, -1, -1], [-5, 3, -1], [-131072, -131072], [131072, -131072], [-1, 1], [-524288, -524288, -524288],
                [-1000, 500, 400, 99, 2, -1], [0, -1], [-1, 0], [-1, 0, 0]):
        taps = [[v + 7 * j if abs(v) < 500000 else v for j in range(N)] for v in pat]
        taps = [[max(-524288, min(524287, x)) for x in t] for t in taps]
        await tb.group(rng, taps, tag=f"acc02 {pat}")
        await tb.idle(rng, 1)
    # tung cot cac dau khac nhau trong cung group
    taps = [[(-1) ** j * (k + 1) * 1000 for j in range(N)] for k in range(6)]
    await tb.group(rng, taps, tag="acc02 xen ke cot")
    await tb.idle(rng, 2)
    finish(tb, "ACC-02")


@cocotb.test()
async def acc03_single_tap(dut):
    """ACC-03: group 1 tap (first=last=1), khong phu thuoc acc_reg cu; lien tiep moi cycle; sau group dai."""
    tb, rng = await start(dut)
    await release(tb, rng)
    big = [[TMAX] * N for _ in range(10)]
    await tb.group(rng, big, tag="acc03 tao acc_reg lon")      # acc_reg = 1 310 720 (khong 0)
    for _ in range(10):                                         # group 1 tap lien tiep, ngay sau group lon
        await tb.group(rng, [rand_tree(rng)], tag="acc03 single")
    await tb.idle(rng, 2)
    await tb.group(rng, [[-1] * N], tag="acc03 single-neg")
    await tb.group(rng, [[TMIN] * N], tag="acc03 single-min")
    await tb.group(rng, [[0] * N], tag="acc03 single-zero")
    await tb.idle(rng, 2)
    for _ in range(50):                                         # xen group 1 tap voi group 2 tap
        await tb.group(rng, [rand_tree(rng)], tag="mix1")
        await tb.group(rng, [rand_tree(rng), rand_tree(rng)], tag="mix2")
    await tb.idle(rng, 2)
    finish(tb, "ACC-03")


@cocotb.test()
async def acc04_long_extreme(dut):
    """ACC-04: group dai cuc tri: 200 tap x +-131072 (can 26 214 400, can 26 bit); group 4000 tap toan dai 20 bit."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for n in (199, 200):
        await tb.group(rng, [[TMAX] * N for _ in range(n)], tag=f"acc04 +max n={n}")
        await tb.group(rng, [[TMIN] * N for _ in range(n)], tag=f"acc04 -max n={n}")
    await tb.group(rng, [[TMAX if (j + k) % 2 == 0 else TMIN for j in range(N)] for k in range(200)], tag="acc04 xen ke")
    await tb.group(rng, [[TMAX] * 100 + [TMIN] * 100][0:0] or [[TMAX] * N for _ in range(100)] + [[TMIN] * N for _ in range(100)],
                   tag="acc04 +100 -100")
    await tb.group(rng, [[524287] * N for _ in range(4000)], tag="acc04 stress +20bit 4000")
    await tb.group(rng, [[-524288] * N for _ in range(4000)], tag="acc04 stress -20bit 4000")
    await tb.idle(rng, 2)
    finish(tb, "ACC-04")


@cocotb.test()
async def acc05_bubbles(dut):
    """ACC-05: bong bong valid=0 trong group (rac tren tree_in, first_in, last_in); acc_reg giu (REQ-ACC-04)."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for nb in (1, 2, 3, 5):
        taps = [rand_tree(rng) for _ in range(5)]
        await tb.group(rng, taps, gaps={1: nb, 3: nb}, tag=f"acc05 nb={nb}")
        await tb.group(rng, [rand_tree(rng)], gaps={0: nb}, tag="acc05 truoc-single")
    for _ in range(400):
        taps = [rand_tree(rng) for _ in range(rng.randint(1, 10))]
        await tb.group(rng, taps, gaps="rand", tag="acc05 rand")
    await tb.idle(rng, 3)
    finish(tb, "ACC-05")


@cocotb.test()
async def acc06_back_to_back(dut):
    """ACC-06: nhieu group lien tiep khong khoang trong va co khoang trong; first_in tap dau cua group moi xoa acc."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for _ in range(300):
        await tb.group(rng, [rand_tree(rng) for _ in range(rng.randint(1, 9))], tag="acc06 b2b")
    await tb.idle(rng, 1)
    for _ in range(200):
        await tb.group(rng, [rand_tree(rng) for _ in range(rng.randint(1, 9))], tag="acc06 gap")
        await tb.idle(rng, rng.randint(1, 4))
    # co lap tung cot
    for j in range(N):
        t = [[0] * N for _ in range(4)]
        for k in range(4): t[k][j] = (k + 1) * (-1) ** k * 1234
        await tb.group(rng, t, tag=f"acc06 iso col {j}")
        COV.iso[j] = True
    await tb.idle(rng, 2)
    finish(tb, "ACC-06")


@cocotb.test()
async def acc08_reset(dut):
    """ACC-08: reset bat dong bo giua cycle, giua group / ngay sau last / luc rong; group moi ngay sau nha reset."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for case in range(60):
        n = rng.randint(2, 6)
        taps = [rand_tree(rng, 1) for _ in range(n)]
        cut = case % (n + 1)                                  # reset sau `cut` tap; cut == n: ngay sau last
        for k in range(cut):
            await tb.cycle(1, taps[k], 1 if k == 0 else 0, 1 if k == n - 1 else 0, 1, "acc08 pre")
        if case % 3 == 0:
            await tb.garbage(rng, "acc08 bubble")
        await tb.cycle(rng.randint(0, 1), rand_tree(rng), rng.randint(0, 1), rng.randint(0, 1), 0, f"acc08 cut={cut}/{n}")
        for _ in range(rng.randint(0, 2)):
            await tb.cycle(1, rand_tree(rng), 1, 1, 0, "acc08 hold-reset")
        await tb.group(rng, [rand_tree(rng) for _ in range(rng.randint(1, 4))], tag="acc08 first-after-reset")
        await tb.idle(rng, 2)
    # ngay sau reset, nhieu group 1 tap
    finish(tb, "ACC-08")


@cocotb.test()
async def acc09_x(dut):
    """ACC-09 (Icarus): X tren tree_in/first_in/last_in khi valid=0 khong lam ban acc_reg, acc_out, acc_out_valid."""
    tb, rng = await start(dut, x_inputs=True)
    for _ in range(3):
        await tb.cycle(0, None, None, None, 1, "x-idle")
    await tb.cycle(1, rand_tree(rng), 1, 0, 1, "x-first")
    for _ in range(3):
        await tb.cycle(0, None, None, None, 1, "x-bubble")
    await tb.cycle(1, rand_tree(rng), 0, 1, 1, "x-last")
    await tb.cycle(0, None, None, None, 1, "x-after")
    await tb.cycle(1, rand_tree(rng), 1, 1, 1, "x-single")
    await tb.cycle(0, None, None, None, 1, "x-after2")
    await tb.cycle(1, None, None, None, 0, "x-rst")
    await tb.cycle(0, None, None, None, 1, "x-after-rst")
    await tb.group(rng, [rand_tree(rng), rand_tree(rng)], tag="x-group-after")
    finish(tb, "ACC-09")


@cocotb.test()
async def acc11_random_with_reset(dut):
    """ACC-11: dai, group do dai/bong bong/reset ngau nhien."""
    tb, rng = await start(dut)
    await release(tb, rng)
    for _ in range(4000):
        r = rng.random()
        if r < 0.03:
            await tb.cycle(rng.randint(0, 1), rand_tree(rng), rng.randint(0, 1), rng.randint(0, 1), 0, "acc11 rst")
            for _ in range(rng.randint(0, 2)):
                await tb.cycle(rng.randint(0, 1), rand_tree(rng), rng.randint(0, 1), rng.randint(0, 1), 0, "acc11 rst-hold")
            await tb.cycle(0, [0] * N, 0, 0, 1, "acc11 release")
        else:
            ln = rng.choice([1, 1, 2, 3, 4, 8, 9, 20, 72, 73])
            await tb.group(rng, [rand_tree(rng) for _ in range(ln)], gaps="rand" if rng.random() < 0.5 else None, tag="acc11")
            if rng.random() < 0.3:
                await tb.idle(rng, rng.randint(1, 3))
    finish(tb, "ACC-11")


@cocotb.test()
async def zz_report(dut):
    await Timer(1, "ns")
    ok, txt = COV.report()
    dut._log.info("FUNCTIONAL COVERAGE (cocotb):\n" + txt)
    dut._log.info(f"kiem mem: {len(SOFT)} lech")
    out = os.environ.get("COV_OUT")
    if out:
        with open(out, "w") as f:
            f.write(txt + f"\nSOFT={len(SOFT)}\nALL_COV={'1' if ok else '0'}\n")
    assert ok, "functional coverage chua dat 100%"
    assert len(SOFT) == 0, f"kiem mem: {SOFT[:3]}"
