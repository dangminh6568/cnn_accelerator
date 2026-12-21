"""Mo hinh tham chieu control_fsm v4.0 (muc thanh ghi, chinh xac theo cycle).
Khong dung bo dem tang dan nhu RTL: vi tri tap duoc GIAI MA tu chi so tap n bang div/mod (thu tu Muc 2.2:
oy, ox, cout_tile, ky, kx, cin_tile; cin_tile thay doi nhanh nhat). Hai co che doc lap nhau khop thi moi dang tin.
"""
import os
FIXED = os.environ.get("FSM_FIX", "0") == "1"      # 1 = control_fsm da sua OI-02: them stall khi oy vua doi (oy != oy_prev)
IDLE, LW, LB, LS, RUN, DRAIN, DONE = range(7)
ENC = {IDLE: 0, LW: 1, LB: 2, RUN: 3, DRAIN: 4, DONE: 5, LS: 6}     # ma hoa cua RTL (chi dung cho kiem tra trong)
PIPE = 5            # PIPE_DELAY_TREE
TOTAL = 9           # PIPE_DELAY_TOTAL
COUT_TILE = 8


class XType:
    """Gia tri X (don't care): dung vao dieu kien => loi bench."""
    def __bool__(self):
        raise RuntimeError("model dung gia tri X (khong duoc phep)")
    def __repr__(self):
        return "X"


X = XType()


class Cfg:
    def __init__(self, K, ncin, ncout, oh, ow, skip=0):
        self.K, self.ncin, self.ncout, self.oh, self.ow, self.skip = K, ncin, ncout, oh, ow, skip

    @property
    def gsz(self):
        return self.K * self.K * self.ncin

    @property
    def total(self):
        return self.oh * self.ow * self.ncout * self.gsz

    def decode(self, n):
        """(oy, ox, cout, ky, kx, cin) cua tap thu n (n = total cho oy = oh, con lai 0)."""
        cin = n % self.ncin
        r = n // self.ncin
        kx = r % self.K
        r //= self.K
        ky = r % self.K
        r //= self.K
        ct = r % self.ncout
        r //= self.ncout
        ox = r % self.ow
        oy = r // self.ow
        return (oy, ox, ct, ky, kx, cin)

    def __repr__(self):
        return f"K{self.K} ncin{self.ncin} ncout{self.ncout} {self.oh}x{self.ow} skip{self.skip}"


class FsmModel:
    def __init__(self):
        self.reset()

    def reset(self):
        self.st = IDLE
        self.n = 0
        self.dcnt = 0
        self.view = (0, 0, 0, 0, 0, 0)               # (oy, ox, cout, ky, kx, cin) dang nhin thay o cong
        self.pipe = [(0, 0, 0)] * PIPE               # (first, last, cout)
        self.oyp = 0                                 # oy_prev_q (chi dung khi FIXED)

    def _tap(self, I):
        if self.st != RUN:
            return 0
        c = I["cfg"]
        boundary = (self.n % c.gsz) == 0
        stall = (boundary and I["af"]) or (not I["wr"]) or (FIXED and self.view[0] != self.oyp)
        return 0 if stall else 1

    def comb(self, I):
        st = self.st
        f, l, ct = self.pipe[-1]
        o = dict(busy=int(st in (LW, LB, LS, RUN, DRAIN)), done=int(st == DONE), tap=self._tap(I),
                 view=self.view, first=f, last=l, bias_en=l, bias_base=ct * COUT_TILE)
        return o

    def step(self, I):
        st = self.st
        tap = self._tap(I)
        new_pipe0 = (0, 0, self.view[2])
        if tap:
            c = I["cfg"]
            g = self.n % c.gsz
            new_pipe0 = (int(g == 0), int(g == c.gsz - 1), self.view[2])
        nst = st
        old_oy = self.view[0]
        if st == IDLE:
            self.n = 0
            self.dcnt = 0
            self.view = (0, 0, 0, 0, 0, 0)
            if I["fs"]:
                nst = LW
        elif st == LW:
            if I["wld"]:
                nst = LB
        elif st == LB:
            if I["bld"]:
                nst = LS if I["cfg"].skip else RUN
        elif st == LS:
            if I["sld"]:
                nst = RUN
        elif st == RUN:
            if tap:
                c = I["cfg"]
                last_tap = (self.n == c.total - 1)
                self.n += 1
                self.view = c.decode(self.n)
                if last_tap:
                    nst = DRAIN
        elif st == DRAIN:
            if self.dcnt == TOTAL:
                nst = DONE
            self.dcnt += 1
        elif st == DONE:
            self.dcnt = 0
            nst = IDLE
        self.pipe = [new_pipe0] + self.pipe[:-1]
        self.oyp = old_oy
        self.st = nst
