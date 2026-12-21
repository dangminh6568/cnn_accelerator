"""Mo hinh tham chieu cfg_reg_block v4.0 (spec Muc 6.1), muc thanh ghi, chinh xac theo cycle.

Gia tri dan xuat KHONG tinh bang cong thuc dong (de khong lap lai RTL) ma dem truc tiep:
  so vi tri cua so: VALID = so y trong {0, s, 2s, ...} thoa y + K <= in;  SAME = so y thoa y < in
  pad_total = max((out - 1) * s + K - in, 0);  pad_top = pad_total // 2
"""
CTRL, STATUS, CFG0, CFG1, CFG2, REQ, POST = 0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x18
ADDRS = (CTRL, STATUS, CFG0, CFG1, CFG2, REQ, POST)
MAX_CIN = MAX_COUT = 64
MAX_DIM = 256
CIN_TILE = COUT_TILE = 8
DIM_W = 10
FIELDS = ("K", "stride", "pad", "inch", "outch", "inh", "inw", "rq", "relu", "skip_en", "skip_shift")


def out_dim(n, K, s, same):
    if same:
        return sum(1 for y in range(0, n, s))
    return sum(1 for y in range(0, n, s) if y + K <= n)


def pad_total(n, K, s, out):
    return max((out - 1) * s + K - n, 0)


def ceil_div(a, b):
    return -(-a // b)


class CfgModel:
    def __init__(self):
        self.reset()

    def reset(self):
        self.K = self.stride = self.pad = 0
        self.inch = self.outch = 0
        self.inh = self.inw = 0
        self.rq = 0
        self.relu = self.skip_en = self.skip_shift = 0
        self.done = 0

    # ---- trang thai -> dau ra (chi phu thuoc thanh ghi)
    def error(self):
        return int(self.K not in (1, 3, 5) or self.stride not in (1, 2)
                   or not (1 <= self.inch <= MAX_CIN) or not (1 <= self.outch <= MAX_COUT)
                   or not (1 <= self.inh <= MAX_DIM) or not (1 <= self.inw <= MAX_DIM)
                   or (self.skip_en == 1 and self.skip_shift > 23))

    def h_defined(self):
        """out_h / pad_top co nghia (spec: chi khi cfg_error = 0; VALID anh < kernel la OI-05)."""
        return self.error() == 0 and (self.pad == 1 or self.inh >= self.K)

    def w_defined(self):
        return self.error() == 0 and (self.pad == 1 or self.inw >= self.K)

    def derived(self):
        """Tra ve dict; gia tri khong co nghia = None."""
        if self.error():
            return dict(out_h=None, out_w=None, pad_top=None, pad_left=None, nci=None, nco=None)
        d = dict(nci=ceil_div(self.inch, CIN_TILE), nco=ceil_div(self.outch, COUT_TILE))
        for key, n, okf in (("h", self.inh, self.h_defined()), ("w", self.inw, self.w_defined())):
            if okf:
                o = out_dim(n, self.K, self.stride, self.pad == 1)
                d["out_" + key] = o
                d["pad_" + ("top" if key == "h" else "left")] = (pad_total(n, self.K, self.stride, o) // 2) if self.pad == 1 else 0
            else:
                d["out_" + key] = None
                d["pad_" + ("top" if key == "h" else "left")] = None
        return d

    def raw(self):
        return dict(kernel_size=self.K, stride=self.stride, pad_mode=self.pad, in_channels=self.inch, out_channels=self.outch,
                    in_height=self.inh, in_width=self.inw, requant_shift=self.rq, relu_bypass=self.relu,
                    skip_en=self.skip_en, skip_shift=self.skip_shift)

    def status(self, busy):
        return (self.error() << 2) | (self.done << 1) | (busy & 1)

    def read(self, addr, busy):
        if addr == STATUS:
            return self.status(busy)
        if addr == CFG0:
            return self.K | (self.stride << 3) | (self.pad << 5)
        if addr == CFG1:
            return self.inch | (self.outch << 8)
        if addr == CFG2:
            return self.inh | (self.inw << 10)
        if addr == REQ:
            return self.rq
        if addr == POST:
            return self.relu | (self.skip_en << 1) | (self.skip_shift << 2)
        return 0

    # ---- dau ra to hop theo dau vao cycle hien tai
    def comb(self, I):
        wen, addr, wd, ren, busy = I["wen"], I["addr"], I["wdata"], I["ren"], I["busy"]
        return dict(
            frame_start=int(wen == 1 and addr == CTRL and (wd & 1) == 1 and self.error() == 0),
            soft_reset=int(wen == 1 and addr == CTRL and ((wd >> 1) & 1) == 1 and busy == 0),
            rdata=self.read(addr, busy) if ren == 1 else 0)

    # ---- canh len
    def step(self, I):
        fs = self.comb(I)["frame_start"]
        if I["wen"] == 1:
            a, w = I["addr"], I["wdata"]
            if a == CFG0:
                self.K, self.stride, self.pad = w & 7, (w >> 3) & 3, (w >> 5) & 1
            elif a == CFG1:
                self.inch, self.outch = w & 0xFF, (w >> 8) & 0xFF
            elif a == CFG2:
                self.inh, self.inw = w & 0x3FF, (w >> 10) & 0x3FF
            elif a == REQ:
                self.rq = w & 31
            elif a == POST:
                self.relu, self.skip_en, self.skip_shift = w & 1, (w >> 1) & 1, (w >> 2) & 31
        if fs:
            self.done = 0
        elif I["done_in"] == 1:
            self.done = 1


# ---- ma hoa gia tri ghi cho tung thanh ghi
def w_cfg0(K, stride, pad):
    return (K & 7) | ((stride & 3) << 3) | ((pad & 1) << 5)


def w_cfg1(inch, outch):
    return (inch & 0xFF) | ((outch & 0xFF) << 8)


def w_cfg2(inh, inw):
    return (inh & 0x3FF) | ((inw & 0x3FF) << 10)


def w_post(relu, skip_en, skip_shift):
    return (relu & 1) | ((skip_en & 1) << 1) | ((skip_shift & 31) << 2)
