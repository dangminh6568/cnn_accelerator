"""Mo hinh tham chieu line_buffer v4.0 (spec Muc 6.4).

Hai tang, doc lap voi RTL:
 1. ideal_tap(): gia tri "dung" cua mot tap = phan tu cua anh DA ZERO-PAD (numpy-style), khong co khai niem slot/hang dem.
    Day la thuoc tinh cap he thong (REQ-SYS-01): pixel (oy*s+ky-pad_top, ox*s+kx-pad_left), kenh 8t..8t+7, 0 neu ngoai anh.
 2. LbModel: mo hinh CHINH XAC THEO CYCLE cua hanh vi duoc ghi trong spec (slot r mod 5, written_row, max_row_needed la THANH GHI
    tre 1 cycle so voi oy => OI-02).  Mo hinh nay co tinh KHONG sua OI-02: no mo ta spec nhu da viet.
    LbModel khop RTL <=> RTL dung spec; ideal_tap khop LbModel <=> spec dung (REQ-LBUF-07).
"""
K_MAX = 5
MAXDIM = 256
M32 = (1 << 32) - 1


def out_dim(n, K, s, same):
    return sum(1 for y in range(0, n, s) if same or y + K <= n)


def derive(K, stride, same, H, W):
    oh, ow = out_dim(H, K, stride, same), out_dim(W, K, stride, same)
    if same:
        pt = max((oh - 1) * stride + K - H, 0) // 2
        pl = max((ow - 1) * stride + K - W, 0) // 2
    else:
        pt = pl = 0
    return dict(out_h=oh, out_w=ow, pad_top=pt, pad_left=pl)


def tile(pixel, t):
    return (pixel >> (64 * t)) & ((1 << 64) - 1)


def ideal_tap(img, cfg, oy, ox, ky, kx, t):
    """img[r][c] = pixel 512 bit. Tra ve word 64 bit (lane i o [8i+:8])."""
    r = oy * cfg["stride"] + ky - cfg["pad_top"]
    c = ox * cfg["stride"] + kx - cfg["pad_left"]
    if r < 0 or r >= cfg["H"] or c < 0 or c >= cfg["W"]:
        return 0
    return tile(img[r][c], t)


def s_wrap(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


class LbModel:
    def __init__(self):
        self.mem = {}                     # (slot, col) -> pixel; KHONG bi reset (spec 0.5)
        self.reset()

    def reset(self):
        self.K = self.H = self.W = self.stride = self.pt = self.pl = 0
        self.wx = self.wy = 0
        self.wrow = 0
        self.mrn = 0
        self.bv = 0
        self.rd = None                    # None = chua dinh nghia (X)

    # ---- dau ra chi phu thuoc thanh ghi
    def window_ready(self):
        return self.wrow >= self.mrn

    def ready_in(self):
        return not self.window_ready()

    def _mrn_next(self, oy):
        oys = (oy << 1) & 0x3FF if self.stride == 2 else oy
        lhs = (oys + ((self.K - 1) & M32) - self.pt) & M32
        rhs = (self.H - 1) & M32
        if lhs > rhs:
            return s_wrap(self.H + self.pt, 11)
        return s_wrap(oys + self.K, 11)

    def read_info(self, oy, ox, ky, kx):
        r = s_wrap(oy * self.stride + ky - self.pt, 11)
        c = s_wrap(ox * self.stride + kx - self.pl, 11)
        pad = r < 0 or r >= self.H or c < 0 or c >= self.W
        return r, c, pad

    def step(self, I):
        """I: frame_start, cfg(dict K,H,W,stride,pt,pl), valid_in, data, rd_en, oy, ox, ky, kx, cin. Canh len."""
        fs, rdy = I["frame_start"], self.ready_in()
        new_mrn = self._mrn_next(I["oy"])
        new_rd, new_bv = self.rd, I["rd_en"]
        if I["rd_en"]:
            r, c, pad = self.read_info(I["oy"], I["ox"], I["ky"], I["kx"])
            if pad:
                new_rd = 0
            else:
                p = self.mem.get((r % K_MAX, c))
                new_rd = None if p is None else tile(p, I["cin"])
        if fs:
            cf = I["cfg"]
            self.K, self.H, self.W, self.stride, self.pt, self.pl = cf["K"], cf["H"], cf["W"], cf["stride"], cf["pad_top"], cf["pad_left"]
            self.wx = self.wy = 0
            self.wrow = cf["pad_top"]
        elif I["valid_in"] and rdy:
            self.mem[(self.wy, self.wx)] = I["data"]
            if self.wx < ((self.W - 1) & M32):
                self.wx += 1
            else:
                self.wx = 0
                self.wy = self.wy + 1 if self.wy < K_MAX - 1 else 0
                self.wrow = s_wrap(self.wrow + 1, 10)
        self.mrn, self.rd, self.bv = new_mrn, new_rd, new_bv
        return fs
