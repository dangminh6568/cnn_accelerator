"""cocotb testbench cho weight_mem v4.0 (Icarus, 4 trang thai).

Quy uoc thoi gian (giong bias_mem/post_processing): cycle m bat dau o canh XUONG F_m. Dau vao cycle m duoc lai o F_m,
DUT lay mau o canh len R_m (F_m + 5ns). Dau ra "nhin thay o cycle m" doc o F_m truoc khi lai dau vao
cua cycle m (= trang thai sau canh len R_{m-1}).
Hop dong dau vao (test chinh): K in {1,3,5}, num_cin_tiles in 1..8 luc frame_start; tap doc nam trong layer da chot
(ky,kx < K, cin_tile < num_cin_tiles, cout_tile <= 7); khong nap trong luc reset; khong frame_start cung cycle voi valid_in;
khong doc cung cycle voi ghi; sau reset phai frame_start truoc khi doc; <= 1600 word moi lan nap.
Cac truong hop ngoai hop dong chi duoc MO TA o WMEM-13 (khong phai yeu cau).
Cycle ranh co cfg_*, data, last, bo dem doc la RAC (khong chi o cycle valid=0): RTL phai bo qua.
"""
import os
import random
from collections import defaultdict

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.types import LogicArray

from weight_model import WeightModel, DEPTH, WBITS, WMASK, AMASK, addr_formula, enum_taps

SEED = int(os.environ.get("SEED", "1"))
N_RAND = int(os.environ.get("N_RAND", "30000"))
PORT_ONLY = os.environ.get("PORT_ONLY", "0") == "1"
X = object()


# ---------------------------------------------------------------- tien ich
def to_int(s):
    """chuoi '01XZ' -> int, hoac None neu co bit X/Z."""
    return None if s.strip("01") else int(s, 2)


def unpack_words(s, n):
    L = len(s)
    out = []
    for a in range(n):
        out.append(to_int(s[L - (a + 1) * WBITS: L - a * WBITS]))
    return out


def mk(fs=0, cfgk=None, cfgn=None, valid=0, data=None, last=0, rd_en=0, ct=None, ky=None, kx=None, cit=None, exp=None):
    return dict(fs=fs, cfgk=cfgk, cfgn=cfgn, valid=valid, data=data, last=last, rd_en=rd_en,
                ct=ct, ky=ky, kx=kx, cit=cit, exp=exp)


def garbage(rng, **kw):
    """Cycle ranh: valid=0, rd_en=0; last rac."""
    d = mk(last=rng.randint(0, 1))
    d.update(kw)
    return d


def cls_data(v):
    if v is X:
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


# ---------------------------------------------------------------- layer
class Layer:
    def __init__(self, rng, K, ncin, ncout):
        self.K, self.ncin, self.ncout = K, ncin, ncout
        self.taps = enum_taps(K, ncin, ncout)         # thu tu nap
        seen = set()
        self.words = []
        for _ in self.taps:
            w = rng.getrandbits(WBITS)
            while w in seen:
                w = rng.getrandbits(WBITS)
            seen.add(w)
            self.words.append(w)
        self.word_of = dict(zip(self.taps, self.words))

    @property
    def n(self):
        return len(self.taps)


# ---------------------------------------------------------------- coverage
class Cov:
    def __init__(self):
        self.hit = defaultdict(set)
        self.exp = defaultdict(set)
        e = self.exp
        e["C1_load_len"] = {"1", "2-7", "8-63", "64-199", "200-799", "800-1599", "1600"}
        e["C2_K_cin"] = {f"K{k}_cin{n}" for k in (1, 3, 5) for n in range(1, 9)}
        e["C3_data"] = {"zero", "ones", "walk1", "walk0", "random"}
        e["C4_written_addr"] = {str(a) for a in range(DEPTH)}
        e["C5_read_addr"] = {str(a) for a in range(DEPTH)}
        e["C6_read_pattern"] = {"run1", "run2-3", "run4+", "gap1", "gap2-3", "gap4+"}
        e["C7_fs_at_ptr"] = {"0", "1-1598", "1599"}
        for ph in ("early", "late"):
            for p in ("ptr0", "ptr_mid"):
                for r in ("rd_idle", "rd_busy"):
                    e["C8_reset_ctx"].add((ph, p, r))
        e["C9_x"] = {"x_data_idle", "x_last_idle", "x_cnt_idle", "x_cfg_idle", "x_all_reset"}
        e["C10_unknown_read"] = {"unwritten_addr_read"}
        e["C11_last"] = {"last_garbage_idle", "valid_last_both"}
        e["C12_tap"] = {f"K{k}_ky{y}_kx{x}" for k in (1, 3, 5) for y in range(k) for x in range(k)}
        e["C13_tile"] = {f"ct{t}" for t in range(8)} | {f"cit{t}" for t in range(8)}
        e["C14_cfg_garbage"] = {"cfg_changes_without_fs", "fs_with_read"}
        e["C15_addr_extreme"] = {"addr0", "addr1599", "ct7_K5_ncin8"}

    def h(self, g, k):
        self.hit[g].add(k)

    def missing(self):
        return {g: sorted(map(str, self.exp[g] - self.hit[g]))[:10] for g in self.exp if self.exp[g] - self.hit[g]}

    def summary(self):
        return {g: f"{len(self.hit[g] & self.exp[g])}/{len(self.exp[g])}" for g in self.exp}


COV = Cov()
ALL = []


def lenbin(n):
    return ("1" if n == 1 else "2-7" if n <= 7 else "8-63" if n <= 63 else "64-199" if n <= 199 else
            "200-799" if n <= 799 else "800-1599" if n <= 1599 else "1600")


def runbin(n, pre):
    return f"{pre}1" if n == 1 else f"{pre}2-3" if n <= 3 else f"{pre}4+"


# ---------------------------------------------------------------- bench
class Bench:
    def __init__(self, dut, rng):
        self.d, self.rng = dut, rng
        self.model = WeightModel()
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
        self.last_cfg = None
        ALL.append(self)

    @classmethod
    async def create(cls, dut, rng, x_init=False):
        self = cls(dut, rng)
        d = dut
        d.rst_n.value = 0
        xin = dict(data=X, last=X, ct=X, ky=X, kx=X, cit=X, cfgk=X, cfgn=X)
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

    # ---- dong bo mo hinh voi bo nho thuc (noi dung truoc khi nap co the con tu test truoc)
    def resync(self):
        self.model.mem = self._dut_mem()

    def _dut_mem(self):
        """Doc 1600 o nho qua handle phan cap cua cocotb (khong tinh bang bus phang: Icarus tinh lai ca bus moi lan ghi)."""
        mem = self.d.dut.mem
        return [to_int(str(mem[a].value)) for a in range(DEPTH)]

    def full_check(self, tag=""):
        """So sanh TOAN BO 1600 o nho voi mo hinh (o chua nap phai van la X, o da nap phai dung gia tri)."""
        ent = self._dut_mem()
        mo = self.model
        for a in range(DEPTH):
            if mo.mem[a] is None:
                if ent[a] is not None:
                    self._fail(f"{tag} mem[{a}] bi ghi ngoai du kien (mo hinh coi la chua nap)")
            elif ent[a] != mo.mem[a]:
                self._fail(f"{tag} mem[{a}] = {ent[a] and hex(ent[a])}, mong doi {hex(mo.mem[a])} (REQ-WMEM-01)")

    # ---- lai dau vao
    def _fill(self, inp):
        i = dict(inp)
        r = self.rng
        if i["fs"] == 1 and (i["cfgk"] is None or i["cfgn"] is None):
            raise AssertionError("testbench: frame_start phai kem cfg")
        if i["cfgk"] is None:
            i["cfgk"] = r.randint(0, 7)
        if i["cfgn"] is None:
            i["cfgn"] = r.randint(0, 15)
        if i["data"] is None:
            assert i["valid"] != 1, "testbench: valid khong co data"
            i["data"] = r.getrandbits(WBITS)
        for key in ("ct", "ky", "kx", "cit"):
            if i[key] is None:
                assert i["rd_en"] != 1, "testbench: rd_en khong co tap"
                i[key] = r.randint(0, 7)
        return i

    @staticmethod
    def _sv(sig, val, w):
        sig.value = LogicArray("X" * w) if val is X else val

    def _drive(self, inp):
        d = self.d
        for k, hi in (("ct", 7), ("ky", 7), ("kx", 7), ("cit", 7)):
            assert inp[k] is X or 0 <= inp[k] <= hi, f"testbench: {k} ngoai dai"
        assert inp["data"] is X or 0 <= inp["data"] <= WMASK, "testbench: data ngoai dai 512 bit"
        self._sv(d.frame_start, inp["fs"], 1)
        self._sv(d.valid_in, inp["valid"], 1)
        self._sv(d.data_in, inp["data"], WBITS)
        self._sv(d.last_in, inp["last"], 1)
        self._sv(d.rd_en, inp["rd_en"], 1)
        self._sv(d.cout_tile_cnt, inp["ct"], 3)
        self._sv(d.ky, inp["ky"], 3)
        self._sv(d.kx, inp["kx"], 3)
        self._sv(d.cin_tile_cnt, inp["cit"], 3)
        self._sv(d.cfg_kernel_size, inp["cfgk"], 3)
        self._sv(d.cfg_num_cin_tiles, inp["cfgn"], 4)

    def _snap(self):
        d = self.d
        return (str(d.rd_valid.value), str(d.rd_weight_flat.value), str(d.dbg_wr_ptr.value))

    def _fail(self, msg):
        raise AssertionError(f"[cycle {self.m}] {msg}")

    # ---- kiem tra dau ra (trang thai sau canh len truoc)
    def _check_outputs(self):
        d, mo, m = self.d, self.model, self.m
        if not d.rd_valid.value.is_resolvable:
            self._fail("rd_valid chua X/Z")
        if int(d.rd_valid.value) != mo.rv:
            self._fail(f"rd_valid={int(d.rd_valid.value)}, mong doi {mo.rv} (REQ-WMEM-04)")
        got = to_int(str(d.rd_weight_flat.value))
        if mo.rv:
            if mo.rd is not None and got != mo.rd:
                self._fail(f"rd_weight sai (REQ-WMEM-04/05): got={got and hex(got)}\n  exp={hex(mo.rd)}")
            if self.pend_exp is not None and got != self.pend_exp:
                self._fail(f"rd_weight khac word nap theo thu tu duyet cua layer (Muc 2.3): got={got and hex(got)}\n"
                           f"  exp={hex(self.pend_exp)}")
        else:
            if mo.rd is not None and got != mo.rd:
                self.soft.append(f"[cycle {m}] rd_weight khong giu gia tri khi rd_valid=0 (giu {mo.rd and hex(mo.rd)[:12]})")
        if not PORT_ONLY:
            self._check_internal()

    def _check_internal(self):
        d, mo = self.d, self.model
        if not d.dbg_wr_ptr.value.is_resolvable or int(d.dbg_wr_ptr.value) != mo.ptr:
            self._fail(f"wr_ptr={d.dbg_wr_ptr.value}, mong doi {mo.ptr} (REQ-WMEM-01/02)")
        if not d.dbg_kernel.value.is_resolvable or int(d.dbg_kernel.value) != mo.k:
            self._fail(f"kernel_size da chot={d.dbg_kernel.value}, mong doi {mo.k} (REQ-WMEM-02)")
        if not d.dbg_ncin.value.is_resolvable or int(d.dbg_ncin.value) != mo.ncin:
            self._fail(f"num_cin_tiles da chot={d.dbg_ncin.value}, mong doi {mo.ncin} (REQ-WMEM-02)")
        if self.chk_addr is not None:
            a = self.chk_addr
            got = to_int(str(d.dbg_word.value))
            if got != mo.mem[a]:
                self._fail(f"mem[{a}]={got and hex(got)}, mong doi {mo.mem[a] and hex(mo.mem[a])} (REQ-WMEM-01)")
            self.chk_addr = None

    def _assert_reset(self, phase):
        c = self.model
        ptr_ctx = "ptr0" if c.ptr == 0 else "ptr_mid"
        COV.h("C8_reset_ctx", (phase, ptr_ctx, "rd_busy" if (self.prev_rd or c.rv) else "rd_idle"))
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
            self._fail("reset bat dong bo khong dua rd_valid ve 0 ngay (spec 0.5: flop dieu khien co reset)")
        if not PORT_ONLY:
            for nm, sig in (("wr_ptr", d.dbg_wr_ptr), ("kernel_size", d.dbg_kernel), ("num_cin_tiles", d.dbg_ncin)):
                if not sig.value.is_resolvable or int(sig.value) != 0:
                    self._fail(f"reset bat dong bo khong dua {nm} ve 0 ngay (spec 0.5)")
        got = to_int(str(d.rd_weight_flat.value))
        if got != 0:
            self.soft.append(f"[cycle {self.m}] rd_weight khong ve 0 sau reset")

    # ---- mot cycle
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
        exp_addr = None
        wr_addr = None
        if self.armed and not self.rst_low and self.checks:
            self._contract(inp)
            self._cov(inp)
            if inp["rd_en"]:
                exp_addr = addr_formula(inp["ct"], inp["ky"], inp["kx"], inp["cit"], mo.k, mo.ncin) & AMASK
            if inp["valid"] and mo.ptr < DEPTH:
                wr_addr = mo.ptr
            mo.step(inp["fs"], inp["cfgk"], inp["cfgn"], inp["valid"], inp["data"] if inp["valid"] else 0,
                    inp["last"] if inp["valid"] else 0, inp["rd_en"],
                    inp["ct"] if inp["rd_en"] else 0, inp["ky"] if inp["rd_en"] else 0,
                    inp["kx"] if inp["rd_en"] else 0, inp["cit"] if inp["rd_en"] else 0)
            self.pend_exp = inp["exp"]
        elif self.armed and self.rst_low and inp["valid"] == 1 and self.checks:
            self._fail("testbench: nap trong luc reset (ngoai hop dong)")
        self.chk_addr = wr_addr
        d.dbg_idx.value = wr_addr if wr_addr is not None else 0
        self.prev_rd = inp["rd_en"] if inp["rd_en"] in (0, 1) else 0
        await Timer(1, "ns")
        if self.armed and self.checks:
            if int(d.ready_in.value) != 1:
                self._fail("ready_in khac 1 (REQ-WMEM-01)")
            exp_ld = 1 if (inp["valid"] == 1 and inp["last"] == 1) else 0
            if not d.load_done.value.is_resolvable or int(d.load_done.value) != exp_ld:
                self._fail(f"load_done={d.load_done.value}, mong doi {exp_ld} (REQ-WMEM-03)")
            if rst is None and self._snap() != snap:
                self._fail("dau ra thanh ghi doi trong cung cycle sau khi doi dau vao (co duong to hop?)")
            if exp_addr is not None and not PORT_ONLY:
                v = d.dbg_rd_addr.value
                if not v.is_resolvable or int(v) != exp_addr:
                    self._fail(f"rd_addr={v}, mong doi {exp_addr} cho tap ct={inp['ct']} ky={inp['ky']} kx={inp['kx']} "
                               f"cit={inp['cit']} (K={mo.k}, ncin={mo.ncin}) (Muc 2.3)")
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

    def _contract(self, inp):
        mo = self.model
        if inp["valid"] and (inp["fs"] or inp["rd_en"]):
            self._fail("testbench: vi pham hop dong (fs/rd_en cung cycle voi valid_in) trong test chinh")
        if inp["fs"] and not (inp["cfgk"] in (1, 3, 5) and 1 <= inp["cfgn"] <= 8):
            self._fail(f"testbench: cfg ngoai hop dong luc frame_start (K={inp['cfgk']}, ncin={inp['cfgn']})")
        if inp["rd_en"]:
            k, n = mo.k, mo.ncin
            if not (k in (1, 3, 5) and 1 <= n <= 8 and 0 <= inp["ky"] < k and 0 <= inp["kx"] < k and
                    0 <= inp["cit"] < n and 0 <= inp["ct"] <= 7):
                self._fail(f"testbench: tap ngoai layer da chot (K={k}, ncin={n}): {inp['ct'], inp['ky'], inp['kx'], inp['cit']}")

    def _cov(self, inp):
        mo = self.model
        if inp["valid"]:
            COV.h("C3_data", cls_data(inp["data"]))
            COV.h("C4_written_addr", str(mo.ptr))
            self.load_len += 1
            self.n_writes += 1
            if inp["last"]:
                COV.h("C1_load_len", lenbin(self.load_len))
                self.load_len = 0
        if inp["fs"]:
            COV.h("C7_fs_at_ptr", "0" if mo.ptr == 0 else "1599" if mo.ptr == 1599 else "1-1598")
            self.load_len = 0
            if inp["rd_en"]:
                COV.h("C14_cfg_garbage", "fs_with_read")
        else:
            if (inp["cfgk"] is not X and inp["cfgn"] is not X and
                    (inp["cfgk"] != mo.k or inp["cfgn"] != mo.ncin)):
                COV.h("C14_cfg_garbage", "cfg_changes_without_fs")
        if inp["rd_en"]:
            k, n = mo.k, mo.ncin
            a = addr_formula(inp["ct"], inp["ky"], inp["kx"], inp["cit"], k, n)
            COV.h("C2_K_cin", f"K{k}_cin{n}")
            COV.h("C5_read_addr", str(a))
            COV.h("C12_tap", f"K{k}_ky{inp['ky']}_kx{inp['kx']}")
            COV.h("C13_tile", f"ct{inp['ct']}")
            COV.h("C13_tile", f"cit{inp['cit']}")
            if a == 0:
                COV.h("C15_addr_extreme", "addr0")
            if a == DEPTH - 1:
                COV.h("C15_addr_extreme", "addr1599")
            if inp["ct"] == 7 and k == 5 and n == 8:
                COV.h("C15_addr_extreme", "ct7_K5_ncin8")
            if mo.mem[a & AMASK] is None if (a & AMASK) < DEPTH else True:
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

    # ---- thao tac cap cao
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

    async def start(self, K, ncin, **kw):
        await self.cycle(mk(fs=1, cfgk=K, cfgn=ncin, **kw))

    async def load_layer(self, L, gaps=False, check=True):
        await self.start(L.K, L.ncin)
        await self.load(L.words, gaps=gaps)
        await self.idle(1)
        if check:
            self.full_check("sau nap layer")

    async def rd(self, t, L=None, **kw):
        ct, ky, kx, cit = t
        await self.cycle(mk(rd_en=1, ct=ct, ky=ky, kx=kx, cit=cit, exp=L.word_of[t] if L else None, **kw))

    async def finish(self, tag=""):
        await self.idle(3)
        self.full_check(tag or "cuoi test")


def new_rng(name):
    return random.Random(f"{SEED}-{name}")


def rand_layer_cfg(rng):
    return rng.choice((1, 3, 5)), rng.randint(1, 8), rng.randint(1, 8)


# ================================================================= TESTS
@cocotb.test()
async def wmem01_fingerprint(dut):
    """WMEM-01 (REQ-WMEM-01, 02, 04; Muc 2.3): moi (K, num_cin_tiles) hop le, layer day du (8 cout tile): moi tap doc ra DUNG
    word nap o vi tri thu tu duyet cout_tile->ky->kx->cin_tile (kiem doc lap voi cong thuc dia chi)."""
    rng = new_rng("w01")
    b = await Bench.create(dut, rng)
    # doc truoc khi nap gi (neu bo nho con chua biet): lane tra ve X tren Icarus, spec 0.5 noi noi dung khong xac dinh
    await b.start(3, 2)
    await b.rd((0, 0, 0, 0))
    await b.rd((7, 2, 2, 1))
    await b.idle(2)
    for K in (1, 3, 5):
        for ncin in range(1, 9):
            L = Layer(rng, K, ncin, 8)
            await b.load_layer(L, gaps=False, check=(K == 5 and ncin in (1, 8)) or ncin == 4)
            order = list(L.taps)
            if (K + ncin) % 2:
                rng.shuffle(order)                      # xao thu tu; neu chan thi doc theo thu tu FSM
            for t in order:
                await b.rd(t, L)
                if rng.random() < 0.02:
                    await b.idle(rng.randint(1, 3), rng)
            await b.idle(2)
    # layer co it cout tile hon (num_cout_tiles < 8): chi nap n = ncout*K*K*ncin word
    for K, ncin, ncout in [(3, 2, 1), (3, 2, 2), (3, 4, 4), (1, 4, 8), (3, 4, 8), (5, 3, 5), (5, 1, 7), (1, 8, 3), (3, 8, 7)]:
        L = Layer(rng, K, ncin, ncout)
        await b.load_layer(L, gaps=True, check=False)
        for t in L.taps:
            await b.rd(t, L)
    await b.finish()


@cocotb.test()
async def wmem02_ready_loaddone(dut):
    """WMEM-02/03 (REQ-WMEM-01, 03): ready_in luon 1; load_done = valid & last (to hop) voi moi to hop dau vao."""
    rng = new_rng("w02")
    b = await Bench.create(dut, rng)
    await b.start(1, 1)
    for _ in range(40):
        for valid in (0, 1):
            for last in (0, 1):
                if valid:
                    await b.cycle(mk(valid=1, last=last, data=rnd_word(rng)))
                else:
                    re_ = rng.randint(0, 1)
                    await b.cycle(mk(last=last, rd_en=re_, ct=rng.randint(0, 7) if re_ else None,
                                     ky=0 if re_ else None, kx=0 if re_ else None, cit=0 if re_ else None))
    await b.finish()


@cocotb.test()
async def wmem03_pointer_wrap(dut):
    """WMEM-03 (REQ-WMEM-01): lan nap n tu 1..1600 ket thuc bang last_in; lan nap ke tiep bat dau tai 0 (word dau ghi de dia chi 0);
    con tro 11 bit chay den 1599; last_in rac khi valid=0 khong dua con tro ve 0."""
    rng = new_rng("w03")
    b = await Bench.create(dut, rng)
    await b.start(1, 8)
    lens = [1, 2, 3, 7, 8, 9, 63, 64, 65, 199, 200, 201, 799, 800, 1023, 1024, 1025, 1598, 1599, 1600, 1, 1600]
    for n in lens:
        await b.load([rnd_word(rng) for _ in range(n)], gaps=n < 400 and rng.random() < 0.5)
        await b.load([rnd_word(rng) for _ in range(rng.randint(1, 5))])      # lan nap ke tiep ghi de tu 0
        await b.idle(1)
        b.full_check(f"n={n}")
    # last_in rac khi valid=0
    await b.start(1, 8)
    await b.load([rnd_word(rng) for _ in range(5)], last=False)
    for _ in range(10):
        await b.cycle(mk(valid=0, last=1))
    await b.load([rnd_word(rng) for _ in range(3)], last=False)             # tiep tuc tai 5..7
    await b.cycle(mk(valid=1, data=rnd_word(rng), last=1))
    await b.finish()


@cocotb.test()
async def wmem04_frame_start(dut):
    """WMEM-04 (REQ-WMEM-02): frame_start dua wr_ptr ve 0 o nhieu vi tri con tro 0..1599, khong xoa noi dung;
    chot cfg moi; doc cung cycle frame_start dung cau hinh CU."""
    rng = new_rng("w04")
    b = await Bench.create(dut, rng)
    await b.start(3, 4)
    await b.load([rnd_word(rng) for _ in range(DEPTH)])
    for k in (0, 1, 2, 7, 64, 199, 200, 799, 1023, 1024, 1598, 1599):
        K, ncin, _ = rand_layer_cfg(rng)
        await b.cycle(mk(fs=1, cfgk=3, cfgn=4))
        if k:
            await b.load([rnd_word(rng) for _ in range(k)], last=False)
        # frame_start ket hop doc: doc dung cau hinh da chot truoc do (K=3, ncin=4)
        await b.cycle(mk(fs=1, cfgk=K, cfgn=ncin, rd_en=1, ct=rng.randint(0, 7), ky=rng.randint(0, 2), kx=rng.randint(0, 2),
                         cit=rng.randint(0, 3)))
        words = [rnd_word(rng) for _ in range(3)]
        await b.load(words)                       # sau fs: ghi tu 0
        await b.idle(1)
        # doc lai 3 word moi qua cac tap co dia chi 0, 1, 2 (K, ncin moi)
        for p in range(3):
            tap = None
            for t in enum_taps(K, ncin, 8):
                if addr_formula(*t, K, ncin) == p:
                    tap = t
            await b.rd(tap)
        b.full_check(f"fs ptr={k}")
        await b.start(3, 4)                       # tro lai cau hinh K=3, ncin=4 cho vong sau
    await b.finish()


@cocotb.test()
async def wmem05_cfg_latch(dut):
    """WMEM-05 (REQ-WMEM-02): kernel_size/num_cin_tiles CHI chot o frame_start. Cfg doi (rac, ca gia tri ngoai hop dong, ca X) o
    moi cycle khac khong duoc doi dia chi. Moi (K, ncin) tren bo nho day: moi dia chi duoc doc dung (so voi cong thuc Muc 2.3)."""
    rng = new_rng("w05")
    b = await Bench.create(dut, rng)
    await b.start(5, 8)
    await b.load([rnd_word(rng) for _ in range(DEPTH)])
    b.full_check("nap day")
    combos = [(K, n) for K in (1, 3, 5) for n in range(1, 9)]
    rng.shuffle(combos)
    for K, ncin in combos:
        await b.start(K, ncin)
        for ct in range(8):                       # moi tap voi ncout = 8
            for ky in range(K):
                for kx in range(K):
                    for cit in range(ncin):
                        if rng.random() < 0.35 or (ct, ky, kx, cit) in ((0, 0, 0, 0), (7, K - 1, K - 1, ncin - 1)):
                            await b.cycle(mk(rd_en=1, ct=ct, ky=ky, kx=kx, cit=cit))
                            if rng.random() < 0.3:
                                await b.cycle(garbage(rng))
    # cfg cuc doan tren cycle ranh: X o cac cycle khong phai frame_start
    await b.start(3, 5)
    for _ in range(30):
        await b.cycle(mk(cfgk=X, cfgn=X))
        COV.h("C9_x", "x_cfg_idle")
        await b.cycle(mk(rd_en=1, ct=rng.randint(0, 7), ky=rng.randint(0, 2), kx=rng.randint(0, 2), cit=rng.randint(0, 4),
                         cfgk=rng.choice([0, 2, 4, 6, 7]), cfgn=rng.choice([0, 9, 12, 15])))
    await b.finish()


@cocotb.test()
async def wmem06_read_timing(dut):
    """WMEM-06 (REQ-WMEM-04): doc tre 1 cycle; doc don, lien tiep, co khoang trong; rd_en=0 thi rd_valid=0, du lieu giu."""
    rng = new_rng("w06")
    b = await Bench.create(dut, rng)
    L = Layer(rng, 3, 4, 8)
    await b.load_layer(L)
    for _ in range(600):
        k = rng.choice(["single", "burst", "gap"])
        if k == "single":
            await b.rd(rng.choice(L.taps), L)
            await b.idle(rng.randint(1, 4), rng)
        elif k == "burst":
            for _ in range(rng.randint(2, 12)):
                await b.rd(rng.choice(L.taps), L)
        else:
            await b.rd(rng.choice(L.taps), L)
            await b.idle(rng.randint(1, 3), rng)
            await b.rd(rng.choice(L.taps), L)
    await b.finish()


@cocotb.test()
async def wmem07_lane_unpack(dut):
    """WMEM-07 (REQ-WMEM-05): rd_weight[i][j] = bit [(8i+j)*8 +: 8] cua word; moi lane mang byte rieng (co byte am).
    Luot 1: 64 word, moi lane mot byte khac nhau; luot 2: 64 word, moi word chi 1 lane khac 0."""
    rng = new_rng("w07")
    b = await Bench.create(dut, rng)
    p1 = []
    for s_ in range(64):
        w = 0
        for lane in range(64):
            w |= ((lane + 1 + 3 * s_) & 0xFF) << (8 * lane)
        p1.append(w)
    p2 = [((0x80 | (lane & 0x7F)) & 0xFF) << (8 * lane) for lane in range(64)]
    for words in (p1, p2):
        await b.start(1, 8)
        await b.load(words)
        for p in range(64):
            ct, cit = divmod(p, 8)                                # K=1: dia chi = ct*8 + cit
            await b.rd((ct, 0, 0, cit))
            got = to_int(str(dut.rd_weight_flat.value))           # trang thai sau canh len cua cycle doc
            assert got is not None
            for i in range(8):
                for j in range(8):
                    byte = (words[p] >> (8 * (i * 8 + j))) & 0xFF
                    assert ((got >> ((i * 8 + j) * 8)) & 0xFF) == byte, f"lane [{i}][{j}] word {p}"
    await b.finish()


@cocotb.test()
async def wmem08_bit_patterns(dut):
    """WMEM-08 (REQ-WMEM-01, 05): moi bit trong 512 bit nhan ca 0 va 1 (walking-1/0, cuc tri), doc lai bang port."""
    rng = new_rng("w08")
    b = await Bench.create(dut, rng)
    pats = [1 << k for k in range(WBITS)] + [WMASK ^ (1 << k) for k in range(WBITS)] + [0, WMASK, int("55" * 64, 16),
                                                                                         int("AA" * 64, 16)]
    L = Layer(rng, 5, 8, 8)
    L.words = [pats[(a * 7) % len(pats)] if a < 1600 else 0 for a in range(L.n)]
    L.word_of = dict(zip(L.taps, L.words))
    await b.load_layer(L)
    for t in L.taps:
        await b.rd(t, L)
    # lan 2: dich mau di mot doan de moi bit o dia chi khac
    L.words = [pats[(a * 7 + 3) % len(pats)] for a in range(L.n)]
    L.word_of = dict(zip(L.taps, L.words))
    await b.load_layer(L)
    for t in L.taps[::3]:
        await b.rd(t, L)
    await b.finish()


@cocotb.test()
async def wmem09_reset(dut):
    """WMEM-09 (spec 0.5): reset bat dong bo: truoc/sau canh len x con tro 0/giua x doc ban/ranh x xung ngan khong co canh clock.
    wr_ptr, cfg da chot, rd_valid ve 0; noi dung bo nho giu nguyen; sau reset phai frame_start moi doc; nap lai bat dau tai 0."""
    rng = new_rng("w09")
    b = await Bench.create(dut, rng)
    L0 = Layer(rng, 3, 2, 8)
    await b.load_layer(L0)

    async def recover(rd_after=True):
        await b.cycle(mk(), rst="release")
        L = Layer(rng, *rand_layer_cfg(rng))
        await b.start(L.K, L.ncin)
        await b.load(L.words[:rng.randint(1, min(L.n, 40))])
        for _ in range(6):
            t = rng.choice(L.taps)
            if addr_formula(*t, L.K, L.ncin) < 40 and rd_after:
                await b.rd(t)
        await b.idle(2)

    for phase in ("assert_early", "assert_late"):
        for ptr_mid in (0, 1):
            for rd_busy in (0, 1):
                for _ in range(4):
                    await b.start(3, 2)
                    if ptr_mid:
                        await b.load([rnd_word(rng) for _ in range(rng.randint(1, 20))], last=False)
                    else:
                        await b.idle(2)
                    tap = (rng.randint(0, 7), rng.randint(0, 2), rng.randint(0, 2), rng.randint(0, 1))
                    if rd_busy and phase == "assert_early":
                        await b.rd(tap)                                    # rd_valid_q = 1 dang cho => reset phai xoa
                        await b.cycle(garbage(rng), rst=phase)
                    elif rd_busy:
                        await b.cycle(mk(rd_en=1, ct=tap[0], ky=tap[1], kx=tap[2], cit=tap[3]), rst=phase)
                    else:
                        await b.cycle(garbage(rng), rst=phase)
                    for _ in range(2):
                        await b.cycle(garbage(rng))
                    await recover()
    # xung reset ngan KHONG co canh clock
    for ptr_mid in (0, 1):
        for rd_busy in (0, 1):
            for _ in range(6):
                await b.start(3, 2)
                if ptr_mid:
                    await b.load([rnd_word(rng) for _ in range(rng.randint(1, 20))], last=False)
                tap = (rng.randint(0, 7), rng.randint(0, 2), rng.randint(0, 2), rng.randint(0, 1))
                if rd_busy:
                    await b.cycle(mk(rd_en=1, ct=tap[0], ky=tap[1], kx=tap[2], cit=tap[3]), rst="glitch")
                else:
                    await b.cycle(garbage(rng), rst="glitch")
                # sau reset: wr_ptr = 0, cfg = 0 -> nap tu 0 khong can frame_start (con tro ve 0 do reset)
                await b.load([rnd_word(rng) for _ in range(rng.randint(1, 12))])
                L = Layer(rng, 1, 1, 1)
                await b.start(1, 1)
                await b.rd((0, 0, 0, 0))
                await b.idle(2)
    # reset giua luong lien tuc
    for _ in range(30):
        await b.start(1, 8)
        await b.load([rnd_word(rng) for _ in range(rng.randint(1, 15))], last=False)
        await b.cycle(mk(rd_en=1, ct=0, ky=0, kx=0, cit=rng.randint(0, 7)) if rng.random() < 0.5 else mk(),
                      rst=rng.choice(["assert_early", "assert_late"]))
        await b.cycle(mk())
        await recover()
    await b.finish()


@cocotb.test()
async def wmem10_x_propagation(dut):
    """WMEM-10 (Icarus): reset khi moi dau vao la X; data/last/cfg/bo dem doc la X o cycle khong dung thi KHONG anh huong."""
    rng = new_rng("w10")
    b = await Bench.create(dut, rng, x_init=True)
    L = Layer(rng, 3, 3, 8)
    await b.load_layer(L)
    for _ in range(80):
        k = rng.choice(["data", "last", "cnt", "all"])
        if k in ("data", "all"):
            await b.cycle(mk(data=X))
            COV.h("C9_x", "x_data_idle")
        if k in ("last", "all"):
            await b.cycle(mk(last=X))
            COV.h("C9_x", "x_last_idle")
        if k in ("cnt", "all"):
            await b.cycle(mk(ct=X, ky=X, kx=X, cit=X))
            COV.h("C9_x", "x_cnt_idle")
        if k == "all":
            await b.cycle(mk(data=X, last=X, ct=X, ky=X, kx=X, cit=X, cfgk=X, cfgn=X))
            COV.h("C9_x", "x_cfg_idle")
        if rng.random() < 0.3:
            await b.rd(rng.choice(L.taps), L)
    await b.start(3, 3)
    await b.load([rnd_word(rng) for _ in range(6)], last=False)
    for _ in range(5):
        await b.cycle(mk(data=X, last=X, ct=X, ky=X, kx=X, cit=X, cfgk=X, cfgn=X))
    await b.load([rnd_word(rng) for _ in range(4)])
    await b.finish()


@cocotb.test()
async def wmem11_random(dut):
    """WMEM-11: ngau nhien trong hop dong; mat do nap/doc/frame_start/reset doi theo giai doan; ca layer thuc te."""
    rng = new_rng("w11")
    b = await Bench.create(dut, rng)
    K, ncin, _ = rand_layer_cfg(rng)
    await b.start(K, ncin)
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
        mo = b.model
        can_read = mo.k in (1, 3, 5) and 1 <= mo.ncin <= 8

        def tap():
            return dict(ct=rng.randint(0, 7), ky=rng.randint(0, mo.k - 1), kx=rng.randint(0, mo.k - 1),
                        cit=rng.randint(0, mo.ncin - 1))

        r = rng.random()
        if rng.random() < prs:
            rstk = rng.choice(["assert_early", "assert_late"])
            await b.cycle(mk(rd_en=1, **tap()) if (can_read and rng.random() < 0.5) else garbage(rng), rst=rstk)
            for _ in range(rng.randint(0, 2)):
                await b.cycle(garbage(rng))
            await b.cycle(garbage(rng), rst="release")
            cnt = 0
            await b.start(*rand_layer_cfg(rng)[:2])
            continue
        if r < pw:
            last = 1 if (cnt == DEPTH - 1 or rng.random() < 0.003) else 0
            await b.cycle(mk(valid=1, data=rnd_word(rng), last=last))
            cnt = 0 if last else cnt + 1
        elif r < pw + (1 - pw) * pr and can_read:
            fs = rng.random() < pf
            if fs:
                K, ncin, _ = rand_layer_cfg(rng)
                await b.cycle(mk(fs=1, cfgk=K, cfgn=ncin, rd_en=1, **tap()))
                cnt = 0
            else:
                await b.cycle(mk(rd_en=1, **tap()))
        elif rng.random() < pf:
            K, ncin, _ = rand_layer_cfg(rng)
            await b.cycle(mk(fs=1, cfgk=K, cfgn=ncin))
            cnt = 0
        else:
            await b.cycle(garbage(rng))
    await b.finish()


@cocotb.test()
async def wmem12_realistic_layers(dut):
    """WMEM-12 (spec 7.3, 7.4): chuoi 9 run ResNet-8 theo thu tu FSM (cin->kx->ky->cout_tile->ox), moi pixel doc lai toan bo
    weight; kiem tung word voi thu tu nap."""
    rng = new_rng("w12")
    b = await Bench.create(dut, rng)
    runs = [(3, 1, 2), (3, 2, 2), (3, 2, 2), (1, 2, 4), (3, 2, 4), (3, 4, 4), (1, 4, 8), (3, 4, 8), (3, 8, 8)]
    for K, ncin, ncout in runs:
        L = Layer(rng, K, ncin, ncout)
        await b.start(K, ncin)
        await b.load(L.words, gaps=True)
        await b.idle(1)
        for pixel in range(3):
            for ct in range(ncout):
                for ky in range(K):
                    for kx in range(K):
                        for cit in range(ncin):
                            await b.rd((ct, ky, kx, cit), L)
            if pixel == 1:
                await b.idle(2, rng)
        await b.idle(3)
        b.full_check(f"run {K},{ncin},{ncout}")
    await b.finish()


@cocotb.test()
async def wmem13_out_of_contract(dut):
    """WMEM-13 (MO TA, khong phai yeu cau; kiem tra cua bench tat): hanh vi that cua RTL ngoai hop dong."""
    rng = new_rng("w13")
    b = await Bench.create(dut, rng)
    L = Layer(rng, 1, 8, 8)
    await b.load_layer(L, check=False)                # 64 word o dia chi 0..63, K=1, ncin=8
    await b.idle(2)
    b.checks = False
    d = dut

    def word(a):
        return to_int(str(d.dut.mem[a].value))

    def drive(**kw):
        b._drive(b._fill(mk(**kw)))

    # (a) frame_start cung cycle voi valid_in
    await b.cycle(mk(fs=1, cfgk=1, cfgn=8))
    await b.load([11, 22, 33], last=False)                       # ptr = 3
    before = [word(a) for a in range(8)]
    drive(fs=1, cfgk=1, cfgn=8, valid=1, data=555)
    await FallingEdge(d.clk)
    drive()
    await FallingEdge(d.clk)
    after = [word(a) for a in range(8)]
    dut._log.info(f"WMEM-13a: frame_start + valid_in cung cycle (ptr cu = 3): word ghi vao dia chi "
                  f"{[a for a in range(8) if before[a] != after[a]]}; wr_ptr sau = {int(d.dbg_wr_ptr.value)}")
    # (b) doc va ghi cung dia chi cung cycle
    await b.cycle(mk(fs=1, cfgk=1, cfgn=8))
    old0 = word(0)
    drive(valid=1, data=0xABCDEF, rd_en=1, ct=0, ky=0, kx=0, cit=0)
    await FallingEdge(d.clk)
    drive()
    await FallingEdge(d.clk)
    got = to_int(str(d.rd_weight_flat.value))
    dut._log.info(f"WMEM-13b: doc+ghi cung dia chi cung cycle: rd_weight = "
                  f"{'GIA TRI CU' if got == old0 else 'GIA TRI MOI' if got == 0xABCDEF else '?'}; mem[0] sau = {hex(word(0))}")
    # (c) ghi trong luc reset
    await b.cycle(mk(fs=1, cfgk=1, cfgn=8))
    d.rst_n.value = 0
    await Timer(1, "ns")
    drive(valid=1, data=0x123456789)
    await FallingEdge(d.clk)
    await FallingEdge(d.clk)
    drive()
    d.rst_n.value = 1
    await FallingEdge(d.clk)
    dut._log.info(f"WMEM-13c: ghi trong luc reset: mem[0] = {hex(word(0))} (0x123456789 = ghi duoc), wr_ptr = {int(d.dbg_wr_ptr.value)}")
    # (d) doc truoc frame_start sau reset (K = 0, ncin = 0): dia chi = cin_tile
    d.rst_n.value = 0
    await Timer(2, "ns")
    d.rst_n.value = 1
    await FallingEdge(d.clk)
    drive(rd_en=1, ct=5, ky=2, kx=3, cit=2)
    await Timer(1, "ns")
    dut._log.info(f"WMEM-13d: doc ngay sau reset (chua frame_start, K=0, ncin=0): rd_addr = {int(d.dbg_rd_addr.value)} "
                  f"(cong thuc cho cin_tile = 2 => dia chi 2)")
    await FallingEdge(d.clk)
    drive()
    # (e) doc dia chi chua nap (>= so word da nap trong layer nay, vung chua tung ghi)
    await b.cycle(mk(fs=1, cfgk=5, cfgn=8))
    drive(rd_en=1, ct=7, ky=4, kx=4, cit=7)               # dia chi 1599
    await FallingEdge(d.clk)
    drive()
    await FallingEdge(d.clk)
    got = to_int(str(d.rd_weight_flat.value))
    dut._log.info(f"WMEM-13e: doc dia chi 1599 chua tung nap: {'X (chua biet)' if got is None else hex(got)[:20]}")
    # (f) ky=7, kx=7 (ngoai K) : dia chi vuot DEPTH
    drive(rd_en=1, ct=7, ky=7, kx=7, cit=7)
    await Timer(1, "ns")
    a = int(d.dbg_rd_addr.value)
    await FallingEdge(d.clk)
    drive()
    await FallingEdge(d.clk)
    got = to_int(str(d.rd_weight_flat.value))
    dut._log.info(f"WMEM-13f: tap ngoai K (ky=kx=7, K=5, ncin=8, ct=7): rd_addr = {a} ({'>= DEPTH => X' if a >= DEPTH else 'trong mang'}), "
                  f"rd_weight = {'X' if got is None else 'co gia tri'}")
    # (g) nap qua 1600 word khong co last: con tro vuot DEPTH
    await b.cycle(mk(fs=1, cfgk=1, cfgn=8))
    for _ in range(1605):
        drive(valid=1, data=7)
        await FallingEdge(d.clk)
    drive()
    await FallingEdge(d.clk)
    dut._log.info(f"WMEM-13g: 1605 word khong co last_in: wr_ptr = {int(d.dbg_wr_ptr.value)} (word thu 1601.. ghi vao dia chi >= 1600 bi bo)")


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
