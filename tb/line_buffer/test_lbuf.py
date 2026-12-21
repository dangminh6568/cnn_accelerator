"""cocotb testbench line_buffer v4.0 (Icarus, 4 trang thai), kem control_fsm THAT (sel_fsm = 1) cho kiem tra OI-02.

Quy uoc thoi gian (nhu cac module truoc): cycle m bat dau o canh XUONG; dau vao lai o canh xuong, DUT lay mau o canh len (+5 ns).
window_ready / ready_in chi phu thuoc thanh ghi: doc o canh xuong truoc khi lai va doc lai 1 ns sau khi lai (chung minh khong co duong to hop).
Hai tang kiem tra moi tap:  SPEC  = DUT == LbModel (spec nhu da viet, ke ca tre 1 cycle cua max_row_needed);
                            IDEAL = DUT == anh da zero-pad (REQ-SYS-01 / REQ-LBUF-05, 07) -> that bai o day = OI-02.
Hop dong: frame_start cycle khong co valid_in; tap chi duoc phat sau >= 3 cycle ke tu frame_start (FSM can LOAD_WEIGHT, LOAD_BIAS);
K = 1 chi nam trong test lbuf09 (co chu y) va trong cac test khac khi K1=1.
"""
import os
import random
from collections import defaultdict

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer
from cocotb.types import LogicArray

from lbuf_model import LbModel, derive, ideal_tap, tile

SEED = int(os.environ.get("SEED", "1"))
FIX = os.environ.get("FIX", "0") == "1"       # 1 = RTL control_fsm da sua OI-02: tap lai tu bench cung nhuong 1 cycle sau khi oy doi
N_RAND = int(os.environ.get("N_RAND", "40"))
K1 = os.environ.get("K1", "0") == "1"
ALL = []


def val(sig):
    s = str(sig.value)
    return None if s.strip("01") else int(s, 2)


class Cov:
    def __init__(self):
        self.hit = defaultdict(set)
        e = self.exp = defaultdict(set)
        e["C1_cfg"] = {(k, s, p) for k in (1, 3, 5) for s in (1, 2) for p in ("valid", "same")}
        e["C2_nci"] = {"1", "2", "3-7", "8"}
        e["C3_pad_side"] = {"top", "bottom", "left", "right"}
        e["C4_slot_read"] = {f"s{i}" for i in range(5)} | {"row_wrap"}
        e["C5_oy_change"] = {(k, s) for k in (1, 3, 5) for s in (1, 2)}
        e["C6_pace"] = {"host_slow", "tap_slow", "full_speed", "almost_full_stall"}
        e["C7_reset"] = {(k, c) for k in ("early", "late", "glitch") for c in ("idle", "mid")}
        e["C8_size"] = {"W1", "H1", "W256", "H256", "H<K_same"}
        e["C9_misc"] = {"x_data_idle", "restart_mid", "cfg_garbage", "sys_nco>1", "sys_fsm"}

    def h(self, g, k):
        self.hit[g].add(k)

    def missing(self):
        return {g: sorted(map(str, self.exp[g] - self.hit[g]))[:12] for g in self.exp if self.exp[g] - self.hit[g]}

    def summary(self):
        return {g: f"{len(self.hit[g] & self.exp[g])}/{len(self.exp[g])}" for g in self.exp}


COV = Cov()


def mkcfg(K, stride, same, H, W, nci=1, nco=1):
    d = derive(K, stride, same, H, W)
    return dict(K=K, H=H, W=W, stride=stride, same=same, pad_top=d["pad_top"], pad_left=d["pad_left"],
                out_h=d["out_h"], out_w=d["out_w"], nci=nci, nco=nco)


def rand_cfg(rng, ks, big=False):
    K = rng.choice(ks)
    same = rng.choice((0, 1))
    lo = 1 if same else K
    hi = 14 if big else 9
    H, W = rng.randint(lo, hi), rng.randint(lo, hi)
    return mkcfg(K, rng.choice((1, 2)), same, H, W, rng.randint(1, 8), rng.randint(1, 3))


def taps_of(c):
    return [(oy, ox, ky, kx, t) for oy in range(c["out_h"]) for ox in range(c["out_w"]) for co in range(c["nco"])
            for ky in range(c["K"]) for kx in range(c["K"]) for t in range(c["nci"])]


class Bench:
    def __init__(self, dut, rng):
        self.d, self.rng = dut, rng
        self.model = LbModel()
        self.errs = []
        self.pend = None
        self.img = None
        self.cfg = None
        self.accepted = 0
        self.stat = defaultdict(int)
        ALL.append(self)

    @classmethod
    async def create(cls, dut, seed):
        b = cls(dut, random.Random(seed))
        cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
        b.idle_inputs()
        dut.rst_n.value = 0
        await FallingEdge(dut.clk)
        await FallingEdge(dut.clk)
        dut.rst_n.value = 1
        b.model.reset()
        return b

    def fail(self, m):
        if len(self.errs) < 50:
            self.errs.append(m)

    def idle_inputs(self):
        d = self.d
        for s in (d.frame_start, d.valid_in, d.sel_fsm, d.m_rd_en, d.f_weight_done, d.f_bias_done, d.f_almost_full):
            s.value = 0
        for s in (d.cfg_kernel_size, d.cfg_in_height, d.cfg_in_width, d.cfg_stride, d.cfg_pad_top, d.cfg_pad_left, d.m_oy, d.m_ox,
                  d.m_ky, d.m_kx, d.m_cin, d.f_num_cin, d.f_num_cout, d.f_out_h, d.f_out_w):
            s.value = 0
        d.data_in_flat.value = 0

    # ---------------------------------------------------------------- mot cycle
    def sample(self):
        d, m = self.d, self.model
        wr, rdy, bv, rd = val(d.window_ready), val(d.ready_in), val(d.buf_rd_valid), val(d.rd_data_flat)
        if wr != int(m.window_ready()):
            self.fail(f"SPEC window_ready DUT={wr} model={int(m.window_ready())} (wrow={m.wrow} mrn={m.mrn})")
        if rdy != int(m.ready_in()):
            self.fail(f"SPEC ready_in DUT={rdy} model={int(m.ready_in())}")
        if bv != m.bv:
            self.fail(f"SPEC buf_rd_valid DUT={bv} model={m.bv} (REQ-LBUF-06)")
        if m.rd is not None and rd != m.rd:
            self.fail(f"SPEC rd_data DUT={None if rd is None else hex(rd)} model={hex(m.rd)} (REQ-LBUF-06/05)")
        if self.pend is not None:
            ideal, info = self.pend
            self.pend = None
            if rd != ideal:
                same = (m.rd == rd) or m.rd is None
                self.stat["ideal_mismatch"] += 1
                self.stat["ideal_mismatch_" + getattr(self, "mode", "?")] += 1
                self.fail(f"IDEAL{'(=spec model: OI-02)' if same else '(RTL!=spec)'} tap {info} DUT={None if rd is None else hex(rd)} dung={hex(ideal)} model={None if m.rd is None else hex(m.rd)}")
        return wr, rdy

    async def drive(self, I):
        """I: dict dau vao. Tra ve tap hieu dung (rd_en, oy, ox, ky, kx, cin)."""
        d, m = self.d, self.model
        wr0, rdy0 = val(d.window_ready), val(d.ready_in)
        c = I.get("cfg") or {}
        d.frame_start.value = I.get("fs", 0)
        d.cfg_kernel_size.value = I.get("cK", 0)
        d.cfg_in_height.value = I.get("cH", 0)
        d.cfg_in_width.value = I.get("cW", 0)
        d.cfg_stride.value = I.get("cS", 0)
        d.cfg_pad_top.value = I.get("cpt", 0)
        d.cfg_pad_left.value = I.get("cpl", 0)
        d.valid_in.value = I.get("valid", 0)
        d.data_in_flat.value = LogicArray("X" * 512) if I.get("data") is None else I["data"]
        d.sel_fsm.value = I.get("sel", 0)
        d.m_rd_en.value = I.get("rd_en", 0)
        d.m_oy.value, d.m_ox.value = I.get("oy", 0), I.get("ox", 0)
        d.m_ky.value, d.m_kx.value, d.m_cin.value = I.get("ky", 0), I.get("kx", 0), I.get("cin", 0)
        d.f_num_cin.value, d.f_num_cout.value = I.get("fnci", 0), I.get("fnco", 0)
        d.f_out_h.value, d.f_out_w.value = I.get("foh", 0), I.get("fow", 0)
        d.f_weight_done.value, d.f_bias_done.value, d.f_almost_full.value = I.get("wd", 0), I.get("bd", 0), I.get("af", 0)
        await Timer(1, "ns")
        if (val(d.window_ready), val(d.ready_in)) != (wr0, rdy0):
            self.fail("window_ready/ready_in doi theo dau vao trong cycle (co duong to hop)")
        eff = dict(rd_en=val(d.e_rd_en), oy=val(d.e_oy), ox=val(d.e_ox), ky=val(d.e_ky), kx=val(d.e_kx), cin=val(d.e_cin))
        if None in eff.values():
            self.fail(f"tap hieu dung co X: {eff}")
            eff = {k: (v or 0) for k, v in eff.items()}
        mi = dict(frame_start=I.get("fs", 0), cfg=dict(K=I.get("cK", 0), H=I.get("cH", 0), W=I.get("cW", 0), stride=I.get("cS", 0),
                  pad_top=I.get("cpt", 0), pad_left=I.get("cpl", 0)), valid_in=I.get("valid", 0), data=I.get("data"), **eff)
        if eff["rd_en"] and not I.get("fs", 0):
            r, cc, pad = m.read_info(eff["oy"], eff["ox"], eff["ky"], eff["kx"])
            cf = self.cfg
            if cf is not None and self.img is not None:
                ideal = ideal_tap(self.img, dict(cf, stride=m.stride, pad_top=m.pt, pad_left=m.pl), eff["oy"], eff["ox"], eff["ky"], eff["kx"], eff["cin"])
                self.pend = (ideal, (eff["oy"], eff["ox"], eff["ky"], eff["kx"], eff["cin"]))
                if not pad:
                    if r >= self.accepted // max(m.W, 1):
                        self.stat["unsafe_issue"] += 1          # REQ-LBUF-07: doc hang chua ghi xong
                    self.stat["taps_data"] += 1
                    COV.h("C4_slot_read", f"s{r % 5}")
                    if r >= 5:
                        COV.h("C4_slot_read", "row_wrap")
                else:
                    self.stat["taps_pad"] += 1
                    if r < 0:
                        COV.h("C3_pad_side", "top")
                    if r >= m.H:
                        COV.h("C3_pad_side", "bottom")
                    if cc < 0:
                        COV.h("C3_pad_side", "left")
                    if cc >= m.W:
                        COV.h("C3_pad_side", "right")
        m.step(mi)
        await FallingEdge(self.d.clk)
        return eff

    # ---------------------------------------------------------------- reset
    async def reset(self, kind):
        """Reset bat dong bo 3 kieu. Dau vao dua ve nghi truoc (de canh len xen giua khong co hieu ung ngoai y muon)."""
        d = self.d
        self.idle_inputs()
        idle = dict(frame_start=0, cfg=dict(K=0, H=0, W=0, stride=0, pad_top=0, pad_left=0), valid_in=0, data=0, rd_en=0,
                    oy=0, ox=0, ky=0, kx=0, cin=0)
        if kind == "early":
            d.rst_n.value = 0
            await Timer(2, "ns")
            await FallingEdge(d.clk)
            d.rst_n.value = 1
            self.model.reset()
        elif kind == "late":
            self.model.step(idle)                # canh len +5 ns xay ra TRUOC reset (dau vao nghi)
            await Timer(7, "ns")
            d.rst_n.value = 0
            await FallingEdge(d.clk)
            d.rst_n.value = 1
            self.model.reset()
        else:                                    # glitch: xung ngan giua hai canh clock, canh len +5 ns xay ra SAU khi nha reset
            await Timer(1, "ns")
            d.rst_n.value = 0
            await Timer(2, "ns")
            d.rst_n.value = 1
            self.model.reset()
            self.model.step(idle)
            await FallingEdge(d.clk)
        self.pend = None

    # ---------------------------------------------------------------- mot frame
    async def frame(self, c, mode="unit", host_p=0.8, tap_p=0.9, xmode=False, garbage=False, af_p=0.0, startup=None,
                    max_cycles=None, check_mem=True, hold_valid=True):
        d, rng, m = self.d, self.rng, self.model
        self.cfg = c
        self.mode = mode
        H, W, K = c["H"], c["W"], c["K"]
        self.img = [[rng.getrandbits(512) for _ in range(W)] for _ in range(H)]
        self.accepted = 0
        COV.h("C1_cfg", (K, c["stride"], "same" if c["same"] else "valid"))
        COV.h("C2_nci", "1" if c["nci"] == 1 else "2" if c["nci"] == 2 else "8" if c["nci"] == 8 else "3-7")
        if W == 1: COV.h("C8_size", "W1")
        if H == 1: COV.h("C8_size", "H1")
        if W == 256: COV.h("C8_size", "W256")
        if H == 256: COV.h("C8_size", "H256")
        if c["same"] and (H < K or W < K): COV.h("C8_size", "H<K_same")
        if xmode: COV.h("C9_misc", "x_data_idle")
        if garbage: COV.h("C9_misc", "cfg_garbage")
        if mode == "sys":
            COV.h("C9_misc", "sys_fsm")
            if c["nco"] > 1: COV.h("C9_misc", "sys_nco>1")
        if host_p <= 0.1: COV.h("C6_pace", "host_slow")
        if tap_p <= 0.3: COV.h("C6_pace", "tap_slow")
        if host_p >= 1.0 and tap_p >= 1.0: COV.h("C6_pace", "full_speed")
        if af_p > 0: COV.h("C6_pace", "almost_full_stall")
        taps = taps_of(c)
        base = dict(cK=K, cH=H, cW=W, cS=c["stride"], cpt=c["pad_top"], cpl=c["pad_left"], fnci=c["nci"], fnco=c["nco"], foh=c["out_h"],
                    fow=c["out_w"], sel=1 if mode == "sys" else 0)
        sample = self.sample()
        await self.drive(dict(base, fs=1))
        px, i, cyc, pending_valid = 0, 0, 0, False
        startup = rng.randint(3, 6) if startup is None else startup
        wd_at = 1 + rng.randint(0, 3)
        bd_at = wd_at + 1 + rng.randint(0, 3)
        got = 0
        done = False
        after_done = 0
        last_oy = -1
        last_drv_oy = 0
        af = 0
        guard = max_cycles or (len(taps) * 40 + H * W * 30 + 2000)
        seq = []
        while cyc < guard:
            wr, rdy = self.sample()
            I = dict(base, fs=0)
            if garbage:
                I.update(cH=rng.randrange(1024), cW=rng.randrange(1024), cS=rng.randrange(4), cpt=rng.randrange(8), cpl=rng.randrange(8))
                if mode == "unit":      # control_fsm doc cfg_kernel_size TRUC TIEP (REQ-FSM-08): khong duoc doi trong luc chay
                    I["cK"] = rng.randrange(8)
            # host pixel
            if px < H * W:
                if pending_valid or rng.random() < host_p:
                    I["valid"], I["data"] = 1, self.img[px // W][px % W]
                    pending_valid = hold_valid
                elif xmode:
                    I["data"] = None
                else:
                    I["data"] = rng.getrandbits(512)
            elif xmode:
                I["data"] = None
            if mode == "unit":
                if i < len(taps):
                    oy, ox, ky, kx, t = taps[i]
                    I.update(oy=oy, ox=ox, ky=ky, kx=kx, cin=t)
                    settle = FIX and oy != last_drv_oy
                    if cyc + 1 >= startup and wr == 1 and not settle and rng.random() < tap_p:
                        I["rd_en"] = 1
                        i += 1
                        if oy != last_oy:
                            if last_oy >= 0:
                                COV.h("C5_oy_change", (K, c["stride"]))
                            last_oy = oy
                else:
                    I.update(oy=taps[-1][0], ox=taps[-1][1])
            else:
                if cyc == wd_at: I["wd"] = 1
                if cyc == bd_at: I["bd"] = 1
                if af_p > 0:
                    if rng.random() < 0.1:
                        af = 1 if rng.random() < af_p else 0
                    I["af"] = af
            if I.get("valid") and rdy == 1:
                px += 1
                self.accepted += 1
                pending_valid = False
            last_drv_oy = I.get("oy", 0)
            eff = await self.drive(I)
            cyc += 1
            if mode == "sys":
                if eff["rd_en"]:
                    seq.append((eff["oy"], eff["ox"], eff["ky"], eff["kx"], eff["cin"]))
                    if got < len(taps) and seq[-1] != taps[got]:
                        self.fail(f"FSM thu tu tap sai: #{got} DUT={seq[-1]} mong doi={taps[got]}")
                    got += 1
                    if eff["oy"] != last_oy:
                        if last_oy >= 0:
                            COV.h("C5_oy_change", (K, c["stride"]))
                        last_oy = eff["oy"]
                if val(d.done) == 1:
                    done = True
                if done:
                    after_done += 1
                    if after_done > 4:
                        break
            else:
                if i == len(taps) and not I.get("rd_en") :
                    after_done += 1
                    if after_done > 2:
                        break
        else:
            self.fail(f"het gioi han cycle ({guard}): mode={mode} tap {i if mode == 'unit' else got}/{len(taps)}")
        self.sample()
        if mode == "sys" and got != len(taps):
            self.fail(f"FSM phat {got} tap, mong doi {len(taps)}")
        self.stat["frames"] += 1
        self.stat["cycles"] += cyc
        # REQ-LBUF-02: pixel hang r nam o slot r mod 5 (kiem truc tiep bo nho trong)
        if check_mem and not os.environ.get("NOMEM") and px >= H * W and not garbage:
            for r in range(max(0, H - 5), H):
                for cc in rng.sample(range(W), min(W, 6)):
                    v = val(d.dut.row_buf[(r % 5) * 256 + cc])
                    if v != self.img[r][cc]:
                        self.fail(f"REQ-LBUF-02 slot sai: hang {r} cot {cc} o slot {r % 5}: {v if v is None else hex(v)}")
        return cyc


def finish(b, name):
    for line in b.errs[:6]:
        cocotb.log.error(f"{name}: {line}")
    cocotb.log.info(f"{name}: {dict(b.stat)}")
    assert not b.errs, f"{name}: {len(b.errs)} loi, dau tien: {b.errs[0]}"


def kset():
    return (1, 3, 5) if K1 else (3, 5)


# =============================================================== TESTS
@cocotb.test()
async def lbuf01_basic_and_reset(dut):
    """Sau reset: window_ready/ready_in/buf_rd_valid theo spec; 1 frame K=3 SAME 5x5; reset 3 kieu, o nghi va giua frame."""
    b = await Bench.create(dut, SEED * 100 + 1)
    await b.frame(mkcfg(3, 1, 1, 5, 5), tap_p=1.0, host_p=1.0)
    for kind in ("early", "late", "glitch"):
        COV.h("C7_reset", (kind, "idle"))
        await b.reset(kind)
        b.sample()
        await b.frame(mkcfg(3, 2, 1, 6, 5), mode="unit", host_p=0.7)
        # reset giua frame: ngat sau N cycle
        c = mkcfg(3, 1, 1, 8, 8)
        try:
            await b.frame(c, host_p=0.6, tap_p=0.5, max_cycles=rng_n(b, 20, 60), check_mem=False)
        except Exception:
            pass
        b.errs = [e for e in b.errs if "het gioi han" not in e]
        COV.h("C7_reset", (kind, "mid"))
        await b.reset(kind)
        b.sample()
        await b.frame(mkcfg(5, 1, 0, 7, 9), host_p=0.9, tap_p=0.9)
    finish(b, "lbuf01")


def rng_n(b, lo, hi):
    return b.rng.randint(lo, hi)


@cocotb.test()
async def lbuf02_cfg_sweep(dut):
    """Quet K x stride x pad x kich thuoc (SAME 1..8, VALID >= K), nci 1..8."""
    b = await Bench.create(dut, SEED * 100 + 2)
    n = 0
    for K in kset():
        for stride in (1, 2):
            for same in (0, 1):
                sizes = [(h, w) for h in (1, 2, 3, 4, 6, 8) for w in (1, 2, 3, 5, 7)]
                b.rng.shuffle(sizes)
                for H, W in sizes[:(6 if os.environ.get("FAST") else 10)]:
                    if not same and (H < K or W < K):
                        continue
                    await b.frame(mkcfg(K, stride, same, H, W, b.rng.randint(1, 8), b.rng.randint(1, 2)),
                                  mode=b.rng.choice(("unit", "sys")), host_p=b.rng.choice((1.0, 0.7)), tap_p=b.rng.choice((1.0, 0.7)))
                    n += 1
    cocotb.log.info(f"lbuf02: {n} frame")
    finish(b, "lbuf02")


@cocotb.test()
async def lbuf03_channels(dut):
    """Moi cin_tile 0..7 (512 bit pixel day du, kenh 32..63 co du lieu): nci = 1..8, K = 1/3."""
    b = await Bench.create(dut, SEED * 100 + 3)
    for nci in range(1, 9):
        for K in ((1, 3) if K1 else (3,)):
            await b.frame(mkcfg(K, 1, 1, 4, 4, nci, 1), mode=b.rng.choice(("unit", "sys")), host_p=0.9, tap_p=0.9)
    finish(b, "lbuf03")


@cocotb.test()
async def lbuf04_corners(dut):
    """Bien kich thuoc: W=256 (dia chi 1279), H=256 (written_row 258), H=1, W=1."""
    b = await Bench.create(dut, SEED * 100 + 4)
    await b.frame(mkcfg(3, 2, 1, 9, 256, 1, 1), host_p=1.0, tap_p=1.0)
    await b.frame(mkcfg(5, 2, 0, 9, 256, 1, 1), host_p=1.0, tap_p=1.0)
    await b.frame(mkcfg(3, 2, 1, 256, 2, 1, 1), host_p=1.0, tap_p=1.0)
    await b.frame(mkcfg(5, 1, 1, 256, 1, 1, 1), host_p=1.0, tap_p=1.0, mode="sys")
    await b.frame(mkcfg(3, 1, 1, 1, 7, 2, 1), mode="sys")
    await b.frame(mkcfg(5, 2, 1, 1, 1, 1, 1), mode="sys")
    await b.frame(mkcfg(3, 1, 1, 7, 1, 2, 2), mode="unit")
    finish(b, "lbuf04")


@cocotb.test()
async def lbuf05_pacing(dut):
    """Host cham / tap cham / chay het toc do / almost_full cua FIFO chen vao FSM that."""
    b = await Bench.create(dut, SEED * 100 + 5)
    for hp, tp in ((1.0, 1.0), (0.05, 1.0), (1.0, 0.1), (0.05, 0.1), (0.5, 0.5)):
        for K in kset():
            await b.frame(mkcfg(K, b.rng.choice((1, 2)), b.rng.choice((0, 1)), 8, 8, 2, 1), host_p=hp, tap_p=tp)
    for K in kset():
        await b.frame(mkcfg(K, 1, 1, 8, 7, 2, 2), mode="sys", host_p=0.3, af_p=0.7)
        await b.frame(mkcfg(K, 2, 1, 9, 8, 1, 1), mode="sys", host_p=1.0, af_p=0.0)
    finish(b, "lbuf05")


@cocotb.test()
async def lbuf06_cfg_latch_restart(dut):
    """cfg_* chi duoc chot o frame_start (nhieu rac sau do); frame_start giua frame bat dau lai sach (wr_x, wr_y, written_row)."""
    b = await Bench.create(dut, SEED * 100 + 6)
    for K in kset():
        await b.frame(mkcfg(K, 1, 1, 7, 6, 2, 1), garbage=True, host_p=0.8, tap_p=0.8)
    for K in kset():
        for stop in (7, 25, 70):
            # frame A bi bo dang do (tap/pixel dang chay), frame B khac cau hinh va kich thuoc
            await b.frame(mkcfg(K, 2, 1, 9, 9, 2, 1), host_p=0.7, tap_p=0.7, max_cycles=stop, check_mem=False)
            b.errs = [e for e in b.errs if "het gioi han" not in e]
            COV.h("C9_misc", "restart_mid")
            await b.frame(mkcfg(K, 1, b.rng.choice((0, 1)), b.rng.randint(K, 9), b.rng.randint(K, 9), 1, 1), host_p=0.9)
    finish(b, "lbuf06")


@cocotb.test()
async def lbuf07_x_data(dut):
    """data_in = X khi valid_in = 0 khong duoc lot vao bo nho."""
    b = await Bench.create(dut, SEED * 100 + 7)
    for K in kset():
        await b.frame(mkcfg(K, 1, 1, 6, 6, 2, 1), xmode=True, host_p=0.5)
        await b.frame(mkcfg(K, 2, 0, 9, 7, 3, 1), xmode=True, host_p=0.3, mode="sys")
    finish(b, "lbuf07")


@cocotb.test()
async def lbuf08_random(dut):
    """Ngau nhien co rang buoc (unit + FSM that). K theo K1."""
    b = await Bench.create(dut, SEED * 100 + 8)
    for n in range(N_RAND):
        c = rand_cfg(b.rng, kset(), big=(n % 7 == 0))
        await b.frame(c, mode=b.rng.choice(("unit", "sys", "sys")), host_p=b.rng.choice((1.0, 0.9, 0.5, 0.15, 0.03)),
                      tap_p=b.rng.choice((1.0, 0.8, 0.3)), xmode=b.rng.random() < 0.3,
                      garbage=(b.rng.random() < 0.2), af_p=b.rng.choice((0.0, 0.0, 0.5)))
    finish(b, "lbuf08")


@cocotb.test()
async def lbuf09_oi02_k1(dut):
    """OI-02 (K = 1, stride 1/2, SAME/VALID, nhieu hang): tap dau cua hang output moi co doc hang chua duoc nap khong?
    Chay ca tap lai tu bench (unit) lan control_fsm that (sys). KY VONG tren RTL goc: FAIL (xac nhan OI-02)."""
    b = await Bench.create(dut, SEED * 100 + 9)
    for stride in (1, 2):
        for same in (0, 1):
            for mode in ("unit", "sys"):
                for nci, nco in ((1, 1), (2, 1), (1, 2), (3, 3)):
                    await b.frame(mkcfg(1, stride, same, b.rng.randint(4, 9), b.rng.randint(2, 7), nci, nco), mode=mode, host_p=0.9, tap_p=1.0)
    cocotb.log.info(f"lbuf09: unsafe_issue={b.stat['unsafe_issue']} ideal_mismatch={b.stat['ideal_mismatch']}")
    finish(b, "lbuf09")


@cocotb.test()
async def zz_coverage(dut):
    miss = COV.missing()
    cocotb.log.info(f"coverage: {COV.summary()}")
    if miss:
        cocotb.log.error(f"coverage thieu: {miss}")
    assert not miss, f"functional coverage chua dat 100%: {miss}"
