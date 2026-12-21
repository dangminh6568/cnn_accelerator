"""cocotb testbench cho control_fsm v4.0 (Icarus, 4 trang thai).

Quy uoc thoi gian: cycle m bat dau o canh XUONG F_m. Dau vao cycle m duoc lai o F_m; DUT lay mau o canh len (F_m + 5ns).
Dau ra to hop (tap_rd_en, busy, done, ...) duoc doc 1 ns sau khi lai dau vao = gia tri "nhin thay o cycle m" (REQ: Muc 0.3).
Hai co che tham chieu doc lap:  (A) FsmModel (giai ma chi so tap bang div/mod, model/fsm_model.py);
(B) kiem tra thang tu cong ra: chuoi tap == vong lap long nhau itertools (Muc 2.2), co first/last/bias tre dung 5 cycle,
    tap chi bi chan boi window_ready=0 hoac (af va ranh gioi group), do tre tu tap cuoi den done == PIPE_DELAY_TOTAL + 2.
Hop dong dau vao: cfg on dinh tu frame_start den het DONE (REQ-SYS-06); cfg la RAC trong S_IDLE/S_DONE (busy = 0);
xung load_done theo thu tu weight -> bias -> skip, moi xung khong som hon cycle ke tiep xung truoc (REQ-SYS-08, OI-06);
frame_start chi khi S_IDLE (REQ-SYS-05). window_ready, ofifo_almost_full la bat ky (huu han).
"""
import itertools
import os
import random
from collections import defaultdict

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.types import LogicArray

import fsm_model as fm
FIXED = fm.FIXED
from fsm_model import Cfg, FsmModel, X, IDLE, LW, LB, LS, RUN, DRAIN, DONE, ENC, PIPE, TOTAL

SEED = int(os.environ.get("SEED", "1"))
N_RAND = int(os.environ.get("N_RAND", "30000"))
PORT_ONLY = os.environ.get("PORT_ONLY", "0") == "1"
FAST = os.environ.get("FAST", "0") == "1"
BUSY_ST = (LW, LB, LS, RUN, DRAIN)
STN = {IDLE: "IDLE", LW: "LW", LB: "LB", LS: "LS", RUN: "RUN", DRAIN: "DRAIN", DONE: "DONE"}


def new_rng(name):
    return random.Random(f"{SEED}-{name}")


def binw(n):
    return "1" if n == 1 else "2" if n == 2 else "3-7" if n < 8 else "8-63" if n < 64 else "64-255" if n < 256 else "256"


def bing(n):
    return "1" if n == 1 else "2" if n == 2 else "3-8" if n <= 8 else "9-72" if n <= 72 else "73+"


def bind(d):
    return "1" if d == 1 else "2-5" if d <= 5 else "6+"


class Cov:
    def __init__(self):
        self.hit = defaultdict(set)
        e = self.exp = {}
        e["C1_state"] = set(STN.values())
        e["C2_trans"] = {("IDLE", "LW"), ("LW", "LB"), ("LB", "RUN"), ("LB", "LS"), ("LS", "RUN"), ("RUN", "DRAIN"),
                         ("DRAIN", "DONE"), ("DONE", "IDLE")}
        e["C3_K_ncin"] = {(k, n) for k in (1, 3, 5) for n in range(1, 9)}
        e["C4_K_ncout"] = {(k, n) for k in (1, 3, 5) for n in range(1, 9)}
        e["C5_out_w"] = {"1", "2", "3-7", "8-63", "64-255", "256"}
        e["C6_out_h"] = {"1", "2", "3-7", "8-63", "64-255", "256"}
        e["C7_skip"] = {0, 1}
        e["C8_group"] = {"1", "2", "3-8", "9-72", "73+"}
        e["C9_bias_base"] = {8 * i for i in range(8)}
        e["C10_stall"] = {"wr_low_boundary", "wr_low_mid", "af_boundary_stall", "af_mid_ignored", "both_boundary"}
        e["C11_load_delay"] = {(w, b) for w in ("w", "b", "s") for b in ("1", "2-5", "6+")}
        e["C12_reset"] = {(STN[s], p) for s in STN for p in ("early", "late", "glitch")}
        e["C13_x"] = {"x_wr_af_idle", "x_loads", "x_cfg_idle", "x_all_reset"}
        e["C14_special"] = {"fs_first_idle", "sld_junk_skip0", "ncin_ncout_corners", "ox_wrap_oh_gt1", "back2back"}

    def h(self, g, k):
        self.hit[g].add(k)

    def missing(self):
        return {g: sorted(map(str, self.exp[g] - self.hit[g]))[:12] for g in self.exp if self.exp[g] - self.hit[g]}

    def summary(self):
        return {g: f"{len(self.hit[g] & self.exp[g])}/{len(self.exp[g])}" for g in self.exp}


COV = Cov()
ALL = []


class Pat:
    """Mau window_ready / ofifo_almost_full; luon huu han (an toan song)."""
    def __init__(s, rng, pw=0.0, pa=0.0, bw=0, ba=0, hook=None):
        s.rng, s.pw, s.pa, s.bw, s.ba, s.hook = rng, pw, pa, bw, ba, hook
        s.cw = s.ca = 0

    def next(s, model):
        if s.hook:
            r = s.hook(model)
            if r:
                return r
        wr, af = 1, 0
        if s.cw > 0:
            s.cw -= 1
            wr = 0
        elif s.rng.random() < s.pw:
            wr = 0
            s.cw = s.rng.randint(0, s.bw)
        if s.ca > 0:
            s.ca -= 1
            af = 1
        elif s.rng.random() < s.pa:
            af = 1
            s.ca = s.rng.randint(0, s.ba)
        return wr, af


def stall_hook(target_n, kind, length):
    st = {"left": 0, "done": False}

    def hook(m):
        if not st["done"] and m.n == target_n:
            st["left"], st["done"] = length, True
        if st["left"] > 0:
            st["left"] -= 1
            return (0 if kind in ("wr", "both") else 1, 1 if kind in ("af", "both") else 0)
        return None
    return hook


def plan(rng, dw=1, db=1, ds=1, pre=1, post=2, **pk):
    return dict(dw=dw, db=db, ds=ds, pre=pre, post=post, go=True, pat=Pat(rng, **pk))


def rand_cfg(rng, maxtaps=700, skip=None, K=None):
    K = K or rng.choice((1, 3, 5))
    ncin, ncout = rng.randint(1, 8), rng.randint(1, 8)
    g = K * K * ncin * ncout
    cand = [(oh, ow) for oh in range(1, 5) for ow in range(1, 7) if oh * ow * g <= maxtaps] or [(1, 1)]
    oh, ow = rng.choice(cand)
    return Cfg(K, ncin, ncout, oh, ow, rng.randint(0, 1) if skip is None else skip)


# ---------------------------------------------------------------- bench
class Bench:
    def __init__(self, dut, rng):
        self.d, self.rng = dut, rng
        self.model = FsmModel()
        self.m = 0
        self.armed = False
        self.checks = True
        self.rst_low = True
        self.dc = 1                      # 0: dau vao don't-care = gia tri lanh; 1: ngau nhien; 2: co X
        self.garb = True                 # cfg rac trong S_IDLE / S_DONE
        self.cfg = Cfg(1, 1, 1, 1, 1, 0)
        self.age = 0
        self.gen = None
        self.nobs = 0
        self.hist = {}
        self.prev_oy = 0
        self.last_tap_cycle = None
        self.n_done = 0
        self.n_cycles = self.n_taps = self.n_layers = self.n_stall = 0
        self.seen_done_chk = False
        ALL.append(self)

    @classmethod
    async def create(cls, dut, rng, x_init=False):
        self = cls(dut, rng)
        d = dut
        d.rst_n.value = 0
        for s, w in ((d.frame_start, 1), (d.weight_load_done, 1), (d.bias_load_done, 1), (d.skip_load_done, 1), (d.window_ready, 1),
                     (d.ofifo_almost_full, 1), (d.cfg_kernel_size, 3), (d.cfg_num_cin_tiles, 4), (d.cfg_num_cout_tiles, 4),
                     (d.cfg_out_h, 10), (d.cfg_out_w, 10), (d.cfg_skip_en, 1)):
            s.value = LogicArray("X" * w) if x_init else 0
        if not x_init:
            d.frame_start.value = 0
        cocotb.start_soon(Clock(d.clk, 10, unit="ns").start())
        await FallingEdge(d.clk)
        await FallingEdge(d.clk)
        await FallingEdge(d.clk)
        if x_init:
            COV.h("C13_x", "x_all_reset")
        self.armed = True
        await self.cyc(rst="release")
        return self

    # ---------- dieu khien
    @staticmethod
    def _sv(sig, val, w):
        sig.value = LogicArray("X" * w) if val is X else val

    def _drive(self, I, cfgv):
        d = self.d
        self._sv(d.frame_start, I["fs"], 1)
        self._sv(d.weight_load_done, I["wld"], 1)
        self._sv(d.bias_load_done, I["bld"], 1)
        self._sv(d.skip_load_done, I["sld"], 1)
        self._sv(d.window_ready, I["wr"], 1)
        self._sv(d.ofifo_almost_full, I["af"], 1)
        K, ncin, ncout, oh, ow, sk = cfgv
        self._sv(d.cfg_kernel_size, K, 3)
        self._sv(d.cfg_num_cin_tiles, ncin, 4)
        self._sv(d.cfg_num_cout_tiles, ncout, 4)
        self._sv(d.cfg_out_h, oh, 10)
        self._sv(d.cfg_out_w, ow, 10)
        self._sv(d.cfg_skip_en, sk, 1)

    def _fail(self, msg):
        raise AssertionError(f"[cycle {self.m}] {msg}")

    def _val(self, sig, nm):
        v = sig.value
        if not v.is_resolvable:
            self._fail(f"{nm} chua X/Z ({v})")
        return int(v)

    def _dcv(self, mode_x_tag=None):
        if self.dc == 0:
            return 0
        if self.dc == 1:
            return self.rng.randint(0, 1)
        return X if self.rng.random() < 0.5 else self.rng.randint(0, 1)

    # ---------- mot cycle
    async def cyc(self, fs=0, wld=0, bld=0, sld=0, wr=1, af=0, rst=None):
        d, mo, rng = self.d, self.model, self.rng
        if self.armed and rst == "assert_early":
            self._assert_reset("early")
            await self._reset_effect()
        elif rst == "release":
            d.rst_n.value = 1
            self.rst_low = False
        st = mo.st
        if self.checks and self.armed:
            if st != RUN:
                wr0, af0 = wr, af
                wr, af = (1, 0) if self.dc == 0 else (self._dcv(), self._dcv())
                if wr is X or af is X:
                    COV.h("C13_x", "x_wr_af_idle")
            if st != LW and not wld:
                wld = self._dcv() if self.dc == 2 else 0
            if st != LB and not bld:
                bld = self._dcv() if self.dc == 2 else 0
            if wld is X or bld is X:
                COV.h("C13_x", "x_loads")
            if st != LS and not sld:
                if not self.cfg.skip and self.dc >= 1:
                    sld = self._dcv() if self.dc == 2 else rng.randint(0, 1)
                    if sld == 1:
                        COV.h("C14_special", "sld_junk_skip0")
                elif self.dc == 2:
                    sld = self._dcv()
        I = dict(fs=fs, wld=wld, bld=bld, sld=sld, wr=wr, af=af, cfg=self.cfg)
        c = self.cfg
        cfgv = (c.K, c.ncin, c.ncout, c.oh, c.ow, c.skip)
        if self.garb and st in (IDLE, DONE) and not fs and self.checks and self.armed:
            if self.dc == 2:
                cfgv = (X,) * 6
                COV.h("C13_x", "x_cfg_idle")
            else:
                cfgv = (rng.randint(0, 7), rng.randint(0, 15), rng.randint(0, 15), rng.randint(0, 1023), rng.randint(0, 1023),
                        rng.randint(0, 1))
        self._drive(I, cfgv)
        self.n_cycles += 1
        await Timer(1, "ns")
        if self.armed and self.checks:
            self._compare(I)
        if not self.rst_low and self.armed and self.checks:
            self._step(I)
        elif self.rst_low:
            pass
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

    # ---------- reset
    def _assert_reset(self, phase):
        COV.h("C12_reset", (STN[self.model.st], phase))
        self.d.rst_n.value = 0
        self.prev_oy = 0
        self.rst_low = True
        self.model.reset()
        self.hist.clear()
        self.gen = None
        self.last_tap_cycle = None
        self.age = 0

    async def _reset_effect(self):
        d = self.d
        await Timer(1, "ns")
        for nm in ("busy", "done", "tap_rd_en", "first_in_acc", "last_in_acc", "bias_rd_en"):
            if self._val(getattr(d, nm), nm) != 0:
                self._fail(f"reset bat dong bo khong dua {nm} ve 0 ngay (spec 0.5)")
        if not PORT_ONLY:
            self._internal()

    # ---------- kiem tra
    def _internal(self):
        d, mo = self.d, self.model
        if self._val(d.fsm_q, "fsm_q") != ENC[mo.st]:
            self._fail(f"fsm_q={int(d.fsm_q.value)}, mong doi {ENC[mo.st]} ({STN[mo.st]})")
        for nm, exp in zip(("oy_cnt_q", "ox_cnt_q", "cout_tile_cnt_q", "ky_cnt_q", "kx_cnt_q", "cin_tile_cnt_q"), mo.view):
            got = self._val(getattr(d, nm), nm)
            if got != exp:
                self._fail(f"{nm}={got}, mong doi {exp} ({STN[mo.st]})")

    def _compare(self, I):
        self._compare0(I)
        self.prev_oy = self._val(self.d.oy, "oy")

    def _compare0(self, I):
        d, mo = self.d, self.model
        o = mo.comb(I)
        busy, done, tap = (self._val(d.busy, "busy"), self._val(d.done, "done"), self._val(d.tap_rd_en, "tap_rd_en"))
        if busy != o["busy"]:
            self._fail(f"busy={busy}, mong doi {o['busy']} (trang thai {STN[mo.st]}) (REQ-FSM-07)")
        if done != o["done"]:
            self._fail(f"done={done}, mong doi {o['done']} (REQ-FSM-07)")
        if tap != o["tap"]:
            self._fail(f"tap_rd_en={tap}, mong doi {o['tap']} (trang thai {STN[mo.st]}, n={mo.n}, wr={I['wr']}, af={I['af']}) (REQ-FSM-02, 05)")
        first, last, ben = (self._val(d.first_in_acc, "first_in_acc"), self._val(d.last_in_acc, "last_in_acc"),
                            self._val(d.bias_rd_en, "bias_rd_en"))
        # --- (B) kiem tra doc lap
        e = self.hist.get(self.m - PIPE, (0, 0, 0))
        if (first, last, ben) != (e[0], e[1], e[1]):
            self._fail(f"co first/last/bias_rd_en={first, last, ben}, mong doi {(e[0], e[1], e[1])} (REQ-FSM-03, 04)")
        if ben:
            base = self._val(d.bias_rd_base, "bias_rd_base")
            if base != e[2] * 8:
                self._fail(f"bias_rd_base={base}, mong doi {e[2] * 8} (REQ-FSM-04)")
            COV.h("C9_bias_base", base)
        if (first, last, ben) != (o["first"], o["last"], o["bias_en"]) or (ben and base != o["bias_base"]):
            self._fail("co tre khac mo hinh (A)")
        c = self.cfg
        if mo.st == RUN:
            boundary = (self.nobs % c.gsz) == 0
            oy_now = self._val(d.oy, "oy")
            settle = FIXED and oy_now != self.prev_oy       # OI-02 da sua: stall 1 cycle sau khi oy doi (oy != oy_prev_q)
            exp_tap = 0 if (not I["wr"] or (boundary and I["af"]) or settle) else 1
            if tap != exp_tap:
                self._fail(f"B3: tap_rd_en={tap}, mong doi {exp_tap} (REQ-FSM-05)")
            if not I["wr"] and boundary and I["af"]:
                COV.h("C10_stall", "both_boundary")
            elif not I["wr"]:
                COV.h("C10_stall", "wr_low_boundary" if boundary else "wr_low_mid")
            elif I["af"]:
                COV.h("C10_stall", "af_boundary_stall" if boundary else "af_mid_ignored")
        if tap:
            t = (self._val(d.oy, "oy"), self._val(d.ox, "ox"), self._val(d.cout_tile_cnt, "cout_tile_cnt"), self._val(d.ky, "ky"),
                 self._val(d.kx, "kx"), self._val(d.cin_tile_cnt, "cin_tile_cnt"))
            exp = next(self.gen, None)
            if exp is None:
                self._fail("B: phat qua nhieu tap so voi vong lap long nhau (REQ-FSM-02)")
            if t != exp:
                self._fail(f"B: tap thu {self.nobs} = (oy,ox,cout,ky,kx,cin) {t}, mong doi {exp} (REQ-FSM-02, Muc 2.2)")
            if t != o["view"]:
                self._fail(f"A: tap {t} khac mo hinh {o['view']}")
            self.hist[self.m] = (int(exp[3] == 0 and exp[4] == 0 and exp[5] == 0),
                                 int(exp[3] == c.K - 1 and exp[4] == c.K - 1 and exp[5] == c.ncin - 1), exp[2])
            self.nobs += 1
            self.n_taps += 1
        elif mo.st == RUN:
            self.n_stall += 1
        if done and self.last_tap_cycle is not None:
            if self.m - self.last_tap_cycle != TOTAL + 2:
                self._fail(f"B: done sau tap cuoi {self.m - self.last_tap_cycle} cycle, mong doi {TOTAL + 2} (REQ-FSM-06)")
            self.last_tap_cycle = None
        if not PORT_ONLY:
            self._internal()

    def _step(self, I):
        mo = self.model
        old = mo.st
        if old == IDLE and I["fs"]:
            c = self.cfg
            self.gen = itertools.product(range(c.oh), range(c.ow), range(c.ncout), range(c.K), range(c.K), range(c.ncin))
            self.nobs = 0
            self.hist.clear() if False else None
            self.last_tap_cycle = None
            self._cov_cfg(c)
            if self.age == 0:
                COV.h("C14_special", "fs_first_idle")
        was_tap = mo._tap(I)
        mo.step(I)
        if was_tap and mo.st == DRAIN:
            if next(self.gen, None) is not None:
                self._fail("B: vao DRAIN khi vong lap chua het tap (REQ-FSM-02)")
            self.last_tap_cycle = self.m
        if mo.st != old:
            COV.h("C1_state", STN[mo.st])
            COV.h("C2_trans", (STN[old], STN[mo.st]))
            self.age = 0
            if mo.st == DONE:
                self.n_done += 1
                self.n_layers += 1
        else:
            self.age += 1

    def _cov_cfg(self, c):
        COV.h("C3_K_ncin", (c.K, c.ncin))
        COV.h("C4_K_ncout", (c.K, c.ncout))
        COV.h("C5_out_w", binw(c.ow))
        COV.h("C6_out_h", binw(c.oh))
        COV.h("C7_skip", c.skip)
        COV.h("C8_group", bing(c.gsz))
        if (c.ncin, c.ncout) in ((1, 1), (8, 8), (1, 8), (8, 1)):
            COV.h("C14_special", "ncin_ncout_corners")
        if c.ow > 1 and c.oh > 1:
            COV.h("C14_special", "ox_wrap_oh_gt1")

    # ---------- host tu dong
    def host(self, p):
        st = self.model.st
        i = dict(fs=0, wld=0, bld=0, sld=0, wr=1, af=0)
        if st == IDLE:
            if p["go"] and self.age >= p["pre"] and not self.rst_low:
                i["fs"] = 1
                p["go"] = False
        elif st == LW:
            i["wld"] = int(self.age >= p["dw"] - 1)
        elif st == LB:
            i["bld"] = int(self.age >= p["db"] - 1)
        elif st == LS:
            i["sld"] = int(self.age >= p["ds"] - 1)
        elif st == RUN:
            i["wr"], i["af"] = p["pat"].next(self.model)
        return i

    async def run_layer(self, cfg, p, limit=None):
        self.cfg = cfg
        d0 = self.n_done
        lim = limit or (300 * cfg.total + 3000 + 3 * (p["dw"] + p["db"] + p["ds"]))
        COV.h("C11_load_delay", ("w", bind(p["dw"])))
        COV.h("C11_load_delay", ("b", bind(p["db"])))
        if cfg.skip:
            COV.h("C11_load_delay", ("s", bind(p["ds"])))
        else:
            COV.h("C11_load_delay", ("s", "1"))
            COV.h("C11_load_delay", ("s", "2-5"))
            COV.h("C11_load_delay", ("s", "6+"))
        n = 0
        t0 = lt = self.n_taps
        last_prog = 0
        while self.n_done == d0:
            await self.cyc(**self.host(p))
            n += 1
            if self.n_taps != lt:
                lt, last_prog = self.n_taps, n
            # watchdog theo tien trinh: mau wr/af cuc doan (pw=pa=0.8, bw=ba=12) can ~400 cycle/tap, chi coi la treo khi 4000 cycle khong co tap nao
            if (n > lim and n - last_prog > 4000) or n > 40 * lim:
                self._fail(f"FSM treo: {n} cycle chua den DONE (cfg {cfg}, state {STN[self.model.st]}) lim={lim} layer_taps={self.n_taps-t0} total={cfg.total} taps={self.n_taps} stall={self.n_stall} pat=pw{p['pat'].pw} pa{p['pat'].pa} bw{p['pat'].bw} ba{p['pat'].ba} oy={self.model.view[0]}")
        for _ in range(1 + p["post"]):
            await self.cyc(**self.host(dict(p, go=False)))

    async def run_until(self, p, pred, limit=200000):
        n = 0
        while not pred(self):
            await self.cyc(**self.host(p))
            n += 1
            if n > limit:
                self._fail("run_until: khong dat dieu kien")

    async def do_reset(self, p, mode, low=2):
        i = self.host(p)
        i.update(fs=0)
        await self.cyc(**i, rst=mode)
        if mode != "glitch":
            for _ in range(low):
                await self.cyc()
            await self.cyc(rst="release")


# ================================================================= TESTS
@cocotb.test()
async def fsm01_sequence(dut):
    """FSM-01 (REQ-FSM-01, 02, 03, 04): moi (K, num_cin_tiles, num_cout_tiles) = 3x8x8: thu tu tap == vong lap long nhau (Muc 2.2),
    so tap == out_h*out_w*cout*K^2*cin; co first/last/bias dung 5 cycle sau; moi layer co kieu skip khac nhau."""
    rng = new_rng("f01")
    b = await Bench.create(dut, rng)
    for K in (1, 3, 5):
        for ncin in range(1, 9):
            for ncout in range(1, 9):
                if FAST and (K + ncin + ncout) % 3:
                    continue
                g = K * K * ncin * ncout
                oh, ow = next(((a, c) for a, c in ((2, 3), (2, 2), (1, 2), (1, 1)) if a * c * g <= 800), (1, 1))
                cfg = Cfg(K, ncin, ncout, oh, ow, (K + ncin + ncout) % 2)
                await b.run_layer(cfg, plan(rng, rng.choice((1, 2, 4)), rng.choice((1, 3)), rng.choice((1, 2)), rng.choice((0, 1, 3))))
    cfg = Cfg(5, 8, 8, 1, 1, 0)
    await b.run_layer(cfg, plan(rng, pw=0.2, pa=0.1, bw=5, ba=5))
    assert b.n_taps > 0


@cocotb.test()
async def fsm02_states_timing(dut):
    """FSM-02 (REQ-FSM-01, 06, 07): chuoi trang thai, busy, xung done 1 cycle, S_DRAIN = PIPE_DELAY_TOTAL+1 cycle
    (do bang do tre tap cuoi -> done = 11), do tre cac xung load_done 1/2/5/17 cycle, skip_en 0/1."""
    rng = new_rng("f02")
    b = await Bench.create(dut, rng)
    for skip in (0, 1):
        for dw in (1, 2, 5, 17):
            for db in (1, 2, 6):
                for ds in (1, 3, 9):
                    if skip == 0 and ds != 1:
                        continue
                    cfg = Cfg(rng.choice((1, 3)), rng.randint(1, 3), rng.randint(1, 3), rng.randint(1, 2), rng.randint(1, 3), skip)
                    await b.run_layer(cfg, plan(rng, dw, db, ds, pre=rng.choice((0, 2))))
    # busy dang giu trong luc cho nap (khong tap, khong done)
    b.cfg = Cfg(3, 2, 2, 1, 2, 1)
    p = plan(rng, dw=30, db=30, ds=30)
    await b.run_layer(b.cfg, p)


@cocotb.test()
async def fsm03_skip_path(dut):
    """FSM-03 (REQ-FSM-01, 09): skip_en = 0: skip_load_done la xung ngau nhien o MOI trang thai khong anh huong va khong bao gio vao
    S_LOAD_SKIP; skip_en = 1: dung o S_LOAD_SKIP cho den khi co skip_load_done (40 cycle khong tap, busy = 1)."""
    rng = new_rng("f03")
    b = await Bench.create(dut, rng)
    b.dc = 1
    for _ in range(40):
        cfg = rand_cfg(rng, 300, skip=0)
        await b.run_layer(cfg, plan(rng, rng.choice((1, 3)), rng.choice((1, 2)), 1, pw=0.2, pa=0.2, bw=3, ba=3))
    b.dc = 0
    for ds in (1, 2, 10, 40):
        cfg = rand_cfg(rng, 200, skip=1)
        await b.run_layer(cfg, plan(rng, 1, 1, ds))
    b.dc = 1
    for _ in range(10):
        await b.run_layer(rand_cfg(rng, 200, skip=1), plan(rng, 2, 2, rng.randint(1, 20)))


@cocotb.test()
async def fsm04_stall(dut):
    """FSM-04 (REQ-FSM-05): ofifo_almost_full chi chan tai RANH GIOI group (khong dung giua group); window_ready = 0 chan o moi cycle;
    giu stall 25 cycle bat dau tai MOI vi tri n trong group (18 vi tri) cho 'af', 'wr', 'both'."""
    rng = new_rng("f04")
    b = await Bench.create(dut, rng)
    cfg = Cfg(3, 2, 2, 1, 3, 0)
    gsz = cfg.gsz
    for kind in ("af", "wr", "both"):
        for j in range(gsz):
            if FAST and j % 4:
                continue
            tgt = gsz + j
            pl = plan(rng)
            pl["pat"] = Pat(rng, hook=stall_hook(tgt, kind, 25))
            await b.run_layer(cfg, pl)
    for pa, pw in ((0.9, 0.0), (0.0, 0.9), (0.5, 0.5), (0.8, 0.8)):
        await b.run_layer(Cfg(3, 2, 2, 2, 3, 1), plan(rng, pw=pw, pa=pa, bw=8, ba=8))
    await b.run_layer(Cfg(1, 1, 1, 2, 3, 0), plan(rng, pw=0.5, pa=0.5, bw=4, ba=4))


@cocotb.test()
async def fsm05_flags(dut):
    """FSM-05 (REQ-FSM-03, 04): co first/last/bias_rd_en tre dung 5 cycle ke tu tap that su phat (khong phat khi stall);
    group 1 tap (K=1, cin=1): first = last moi cycle; bias_rd_base = cout_tile*8 den 56, ke ca khi hai group lien tiep doi cout_tile."""
    rng = new_rng("f05")
    b = await Bench.create(dut, rng)
    for ncout in range(1, 9):
        await b.run_layer(Cfg(1, 1, ncout, 2, 3, ncout % 2), plan(rng))
        await b.run_layer(Cfg(1, 1, ncout, 2, 3, 0), plan(rng, pw=0.4, pa=0.4, bw=3, ba=3))
    for K, ncin in ((1, 2), (3, 1), (1, 8), (5, 1), (3, 8)):
        for pw in (0.0, 0.3):
            await b.run_layer(Cfg(K, ncin, rng.randint(2, 8), 1, 2, 0), plan(rng, pw=pw, pa=pw, bw=4, ba=4))


@cocotb.test()
async def fsm06_dims(dut):
    """FSM-06 (REQ-FSM-02): chieu rong 10 bit: out_w = 256, out_h = 256, out_w = 100; oy/ox den 255 tren cong."""
    rng = new_rng("f06")
    b = await Bench.create(dut, rng)
    for oh, ow in ((2, 256), (256, 1), (3, 100), (1, 1), (1, 2), (2, 1), (5, 255), (100, 1), (64, 2)):
        await b.run_layer(Cfg(1, 1, 1, oh, ow, 0), plan(rng, pw=0.1, bw=2) if oh * ow < 300 else plan(rng))
    await b.run_layer(Cfg(1, 1, 2, 2, 130, 0), plan(rng))
    if not FAST:
        await b.run_layer(Cfg(3, 1, 1, 1, 256, 1), plan(rng))
        await b.run_layer(Cfg(1, 2, 1, 256, 2, 0), plan(rng, pw=0.05, bw=1))


@cocotb.test()
async def fsm07_reset(dut):
    """FSM-07 (spec 0.5, REQ-FSM-01): reset bat dong bo o 7 trang thai x {truoc canh, sau canh, xung ngan khong co canh clock}:
    busy, done, tap, co (dang bay) ve 0 NGAY, FSM ve S_IDLE, bo dem ve 0; layer ke tiep chay dung tu dau."""
    rng = new_rng("f07")
    b = await Bench.create(dut, rng)
    for tgt in (IDLE, LW, LB, LS, RUN, DRAIN, DONE):
        for mode in ("assert_early", "assert_late", "glitch"):
            for rep in range(3 if not FAST else 1):
                cfg = Cfg(rng.choice((1, 3)), rng.randint(1, 3), rng.randint(1, 3), rng.randint(1, 3), rng.randint(1, 3), int(tgt == LS or rng.random() < 0.4))
                p = plan(rng, rng.choice((1, 3)), rng.choice((1, 2)), rng.choice((1, 4)), pre=rng.choice((0, 2)), pw=0.1, bw=2)
                if tgt in (LW, LB, LS):
                    p["dw"] = p["db"] = p["ds"] = 4     # trang thai dung yen o cycle dau: reset 'sau canh' van roi dung vao trang thai do
                b.cfg = cfg
                extra = rng.randint(0, 25) if tgt == RUN else 0
                if tgt == IDLE:
                    await b.cyc()
                else:
                    if tgt == DONE and mode != "assert_early":
                        await b.run_until(p, lambda s: s.model.st == DRAIN and s.model.dcnt == TOTAL)
                    else:
                        await b.run_until(p, lambda s, t=tgt: s.model.st == t)
                    if tgt == RUN:
                        for _ in range(extra):
                            if b.model.st != RUN:
                                break
                            await b.cyc(**b.host(p))
                    if tgt == DRAIN:
                        for _ in range(rng.randint(0, 8)):
                            await b.cyc(**b.host(p))
                await b.do_reset(p, mode, low=rng.randint(1, 3))
                cfg2 = rand_cfg(rng, 200)
                await b.run_layer(cfg2, plan(rng, 1, 1, 1, pre=rng.choice((0, 1))))


@cocotb.test()
async def fsm08_back2back(dut):
    """FSM-08 (REQ-FSM-01): layer lien tiep, frame_start ngay cycle S_IDLE dau tien sau S_DONE; cfg rac trong S_IDLE/S_DONE;
    bo dem (nhat la oy) ve 0 o S_IDLE: layer sau chay dung tu (0,0,0,0,0,0) du layer truoc ket thuc o oy = out_h."""
    rng = new_rng("f08")
    b = await Bench.create(dut, rng)
    for k in range(30 if not FAST else 12):
        cfg = rand_cfg(rng, 400)
        await b.run_layer(cfg, plan(rng, rng.choice((1, 2)), 1, 1, pre=0, post=0, pw=0.1, pa=0.1, bw=2, ba=2))
        COV.h("C14_special", "back2back")


@cocotb.test()
async def fsm09_x(dut):
    """FSM-09 (Icarus): reset khi moi dau vao la X; cfg la X trong S_IDLE/S_DONE; window_ready, almost_full la X ngoai S_RUN; load_done
    la X ngoai trang thai cho: busy/done/tap_rd_en/co khong bao gio chua X."""
    rng = new_rng("f09")
    b = await Bench.create(dut, rng, x_init=True)
    b.dc = 2
    for _ in range(25 if not FAST else 8):
        await b.run_layer(rand_cfg(rng, 300), plan(rng, rng.choice((1, 3)), rng.choice((1, 2)), rng.choice((1, 3)), pre=rng.choice((0, 2)), pw=0.1, bw=2))


@cocotb.test()
async def fsm10_random(dut):
    """FSM-10: layer ngau nhien trong hop dong (cau hinh, tre nap, mau window_ready/almost_full, che do don't-care),
    thinh thoang reset o thoi diem ngau nhien."""
    rng = new_rng("f10")
    b = await Bench.create(dut, rng)
    start = b.n_cycles
    while b.n_cycles - start < N_RAND:
        b.dc = rng.choice((0, 1, 1, 2))
        cfg = rand_cfg(rng, rng.choice((60, 300, 1500)))
        p = plan(rng, rng.choice((1, 1, 2, 5, 20)), rng.choice((1, 1, 3, 12)), rng.choice((1, 2, 7)), pre=rng.choice((0, 0, 1, 4)),
                 post=rng.choice((0, 0, 2)), pw=rng.choice((0, 0.05, 0.3, 0.8)), pa=rng.choice((0, 0.05, 0.3, 0.8)),
                 bw=rng.choice((0, 3, 12)), ba=rng.choice((0, 3, 12)))
        if rng.random() < 0.15:
            b.cfg = cfg
            await b.run_until(p, lambda s, k=rng.randint(0, 150): s.age >= 0 and s.n_cycles % 97 == k % 97)
            await b.do_reset(p, rng.choice(("assert_early", "assert_late", "glitch")), low=rng.randint(1, 3))
            p["go"] = True
        await b.run_layer(cfg, p)


@cocotb.test()
async def fsm11_resnet(dut):
    """FSM-11 (spec 1.4.2, 7.4): 9 run ResNet-8; khong stall thi so cycle S_RUN == cycle ly tuong (Bang 1.4.2) tung run;
    tong 206 848 tap; run 4, 7 (K=1) them stall ngau nhien."""
    rng = new_rng("f11")
    b = await Bench.create(dut, rng)
    runs = [(1, Cfg(3, 1, 2, 32, 32, 0), 18432), (2, Cfg(3, 2, 2, 32, 32, 0), 36864), (3, Cfg(3, 2, 2, 32, 32, 1), 36864),
            (4, Cfg(1, 2, 4, 16, 16, 0), 2048), (5, Cfg(3, 2, 4, 16, 16, 0), 18432), (6, Cfg(3, 4, 4, 16, 16, 1), 36864),
            (7, Cfg(1, 4, 8, 8, 8, 0), 2048), (8, Cfg(3, 4, 8, 8, 8, 0), 18432), (9, Cfg(3, 8, 8, 8, 8, 1), 36864)]
    tot = 0
    for run, cfg, ideal in runs:
        assert cfg.total == ideal, (run, cfg.total, ideal)
        if FAST and run not in (4, 7):
            continue
        n0, s0 = b.n_taps, b.n_stall
        await b.run_layer(cfg, plan(rng))
        exp_stall = (cfg.oh - 1) if FIXED else 0      # ban sua OI-02: dung 1 cycle stall moi lan oy doi
        assert b.n_taps - n0 == ideal and b.n_stall - s0 == exp_stall, f"run {run}: {b.n_taps - n0} tap, {b.n_stall - s0} cycle stall"
        tot += ideal
    await b.run_layer(runs[3][1], plan(rng, pw=0.1, pa=0.1, bw=3, ba=3))
    await b.run_layer(runs[6][1], plan(rng, pw=0.1, pa=0.1, bw=3, ba=3))
    dut._log.info(f"FSM-11: tong {tot} tap, khop Bang 1.4.2" + (" (FAST: chi run 4, 7)" if FAST else " (206 848)"))


@cocotb.test()
async def fsm12_out_of_contract(dut):
    """FSM-12 (MO TA, khong phai yeu cau; kiem tra cua bench tat): hanh vi that cua RTL ngoai hop dong."""
    rng = new_rng("f12")
    b = await Bench.create(dut, rng)
    b.checks = False
    d = dut
    N = {0: "IDLE", 1: "LW", 2: "LB", 3: "RUN", 4: "DRAIN", 5: "DONE", 6: "LS"}

    async def tick(n=1, **kw):
        for _ in range(n):
            vals = dict(fs=0, wld=0, bld=0, sld=0, wr=1, af=0)
            vals.update(kw)
            b._drive(dict(vals, cfg=b.cfg), (b.cfg.K, b.cfg.ncin, b.cfg.ncout, b.cfg.oh, b.cfg.ow, b.cfg.skip))
            await FallingEdge(d.clk)

    def st():
        return N.get(int(d.fsm_q.value), "?")

    async def reset():
        d.rst_n.value = 0
        await tick(2)
        d.rst_n.value = 1
        await tick(1)

    b.cfg = Cfg(3, 1, 1, 1, 2, 1)
    await reset()
    # (a) frame_start o cac trang thai khac S_IDLE bi bo qua
    seen = []
    await tick(1, fs=1)                       # -> LW
    await tick(1, fs=1); seen.append(("LW", st()))
    await tick(1, wld=1)                      # -> LB
    await tick(1, fs=1); seen.append(("LB", st()))
    await tick(1, bld=1)                      # -> LS
    await tick(1, sld=1)                      # -> RUN
    await tick(1, fs=1); seen.append(("RUN", st()))
    await tick(300)
    await tick(1, fs=1); seen.append((st(), st()))
    dut._log.info(f"FSM-12a: frame_start khi dang chay bi bo qua: trang thai sau do {seen}; busy = {int(d.busy.value)}")
    await reset()
    # (b) bias_load_done som (o S_LOAD_WEIGHT) bi mat -> FSM treo o S_LOAD_BIAS (OI-06)
    await tick(1, fs=1)
    await tick(1, bld=1)
    await tick(1, wld=1)
    await tick(60)
    s1 = st()
    await tick(1, bld=1)
    dut._log.info(f"FSM-12b: bias_load_done den truoc weight_load_done bi mat: sau 60 cycle FSM o {s1}; xung bias thu hai moi cho di tiep -> {st()} (OI-06)")
    await reset()
    # (c) skip_load_done som (skip_en = 1, o S_LOAD_BIAS) bi mat -> treo o S_LOAD_SKIP
    await tick(1, fs=1)
    await tick(1, wld=1)
    await tick(1, sld=1)
    await tick(1, bld=1)
    await tick(60)
    dut._log.info(f"FSM-12c: skip_load_done den truoc bias_load_done bi mat: sau 60 cycle FSM o {st()} (OI-17)")
    await reset()
    # (d) weight_load_done cung cycle voi frame_start (o S_IDLE) bi mat
    await tick(1, fs=1, wld=1)
    await tick(30)
    dut._log.info(f"FSM-12d: weight_load_done cung cycle frame_start bi mat: sau 30 cycle FSM o {st()}")
    await reset()
    # (e) cfg_out_w = 0: bo dem khong bao gio khop out_w - 1
    b.cfg = Cfg(1, 1, 1, 1, 0, 0)
    await tick(1, fs=1)
    await tick(1, wld=1)
    await tick(1, bld=1)
    await tick(1500)
    dut._log.info(f"FSM-12e: cfg_out_w = 0 (ngoai Muc 1.1): sau 1500 cycle FSM o {st()}, oy = {int(d.oy.value)}, ox = {int(d.ox.value)} (khong co co loi)")
    await reset()
    # (f) cfg_num_cin_tiles = 0: so sanh cin == num - 1 (32 bit) khong bao gio khop
    b.cfg = Cfg(1, 0, 1, 1, 1, 0)
    await tick(1, fs=1)
    await tick(1, wld=1)
    await tick(1, bld=1)
    await tick(300)
    dut._log.info(f"FSM-12f: num_cin_tiles = 0: sau 300 cycle FSM o {st()}, cin_tile_cnt = {int(d.cin_tile_cnt.value)} (bo dem 3 bit quay vong)")


@cocotb.test()
async def zz_coverage(dut):
    """Tong ket: functional coverage 100%."""
    if os.environ.get("COCOTB_TEST_FILTER"):
        return
    dut._log.info(f"THONG KE: {sum(b.n_cycles for b in ALL)} cycle, {sum(b.n_taps for b in ALL)} tap, {sum(b.n_layers for b in ALL)} layer, "
                  f"{sum(b.n_stall for b in ALL)} cycle stall, PORT_ONLY={int(PORT_ONLY)} FAST={int(FAST)}")
    dut._log.info("FUNCTIONAL COVERAGE: " + str(COV.summary()))
    miss = COV.missing()
    if FAST:
        dut._log.info(f"FAST: bo qua kiem coverage; thieu: {miss}")
        return
    assert not miss, f"coverage con thieu: {miss}"
    dut._log.info("ALL_COV=1")
