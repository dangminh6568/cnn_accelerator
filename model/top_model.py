"""Golden model muc he thong cho CONVX v4.0 (Spec Muc 2.2, 2.4, 4.2, 6.1, 7.3, 7.4).
Viet DOC LAP voi RTL: chi dung spec, khong dung code cua cfg_reg_block / line_buffer / ... (so nguyen Python, floor bang >>).
"""
import numpy as np

CT = 8          # CIN_TILE = COUT_TILE


def ceil_div(a, b):
    return -(-a // b)


class Layer:
    """Mot lan chay layer: cau hinh + du lieu. x[H,W,Cin], w[Cout,K,K,Cin], bias[Cout], skip[oh,ow,Cout] | None."""

    def __init__(self, K, stride, same, cin, cout, H, W, x, w, bias, rshift, relu_bypass=0, skip=None, skip_shift=0):
        self.K, self.stride, self.same, self.cin, self.cout, self.H, self.W = K, stride, int(bool(same)), cin, cout, H, W
        self.x, self.w, self.bias = x, w, bias
        self.rshift, self.relu_bypass, self.skip, self.skip_shift = rshift, int(bool(relu_bypass)), skip, skip_shift
        self.skip_en = int(skip is not None)
        self.ncin, self.ncout = ceil_div(cin, CT), ceil_div(cout, CT)
        if same:
            self.oh, self.ow = ceil_div(H, stride), ceil_div(W, stride)
            ph = max((self.oh - 1) * stride + K - H, 0)
            pw = max((self.ow - 1) * stride + K - W, 0)
            self.pt, self.pl = ph // 2, pw // 2
        else:
            self.oh, self.ow = (H - K) // stride + 1, (W - K) // stride + 1
            self.pt = self.pl = 0
        self._acc = None

    # ---- so hoc ----
    def acc(self):
        """sum(act*w) cho moi (oy, ox, cout): int64."""
        if self._acc is None:
            K, s = self.K, self.stride
            pad_b = max((self.oh - 1) * s + K - self.H - self.pt, 0)
            pad_r = max((self.ow - 1) * s + K - self.W - self.pl, 0)
            xp = np.zeros((self.H + self.pt + pad_b, self.W + self.pl + pad_r, self.cin), dtype=np.int64)
            xp[self.pt:self.pt + self.H, self.pl:self.pl + self.W, :] = self.x
            a = np.zeros((self.oh, self.ow, self.cout), dtype=np.int64)
            w = self.w.astype(np.int64)
            for ky in range(K):
                for kx in range(K):
                    patch = xp[ky:ky + (self.oh - 1) * s + 1:s, kx:kx + (self.ow - 1) * s + 1:s, :]
                    a += np.einsum("hwc,oc->hwo", patch, w[:, ky, kx, :])
            self._acc = a
        return self._acc

    def total(self):
        """sum = acc + bias + skip_term (chua ReLU)"""
        t = self.acc() + self.bias.astype(np.int64)[None, None, :]
        if self.skip is not None:
            t = t + (self.skip.astype(np.int64) << self.skip_shift)
        return t

    def out(self):
        t = self.total()
        a = t if self.relu_bypass else np.where(t >= 0, t, 0)
        sh = a >> self.rshift                      # dich phai so hoc = floor
        return np.clip(sh, -128, 127).astype(np.int64)

    # ---- dong goi theo Muc 2.4 ----
    def pixel_words(self):
        out = []
        for y in range(self.H):
            for xx in range(self.W):
                out.append(pack_lanes(self.x[y, xx, :], 64))
        return out

    def weight_words(self):
        out = []
        for ct in range(self.ncout):
            for ky in range(self.K):
                for kx in range(self.K):
                    for ci in range(self.ncin):
                        v = 0
                        for i in range(CT):
                            for j in range(CT):
                                c_in, c_out = ci * CT + i, ct * CT + j
                                if c_in < self.cin and c_out < self.cout:
                                    v |= (int(self.w[c_out, ky, kx, c_in]) & 0xFF) << ((CT * i + j) * 8)
                        out.append(v)
        return out

    def bias_words(self):
        vals = [int(b) for b in self.bias] + [0] * (self.ncout * CT - self.cout)
        return vals          # INT32 co dau (driver tu bu 2)

    def skip_words(self):
        return tensor_words(self.skip, self.cout) if self.skip is not None else []

    def out_words(self):
        return tensor_words(self.out(), self.cout)

    def n_out_words(self):
        return self.oh * self.ow * self.ncout

    def n_taps(self):
        return self.n_out_words() * self.K * self.K * self.ncin


def pack_lanes(vals, nlanes):
    v = 0
    for c in range(nlanes):
        if c < len(vals):
            v |= (int(vals[c]) & 0xFF) << (8 * c)
    return v


def tensor_words(t, cout):
    """[oh,ow,cout] -> danh sach word 64 bit theo thu tu (oy, ox, cout_tile)."""
    oh, ow, _ = t.shape
    nct = ceil_div(cout, CT)
    out = []
    for y in range(oh):
        for x in range(ow):
            for ct in range(nct):
                out.append(pack_lanes(t[y, x, ct * CT:(ct + 1) * CT], CT))
    return out


def words_to_tensor(words, oh, ow, cout):
    """word output (64 bit) -> [oh,ow,cout] (int8 co dau); lane du bi bo."""
    nct = ceil_div(cout, CT)
    t = np.zeros((oh, ow, cout), dtype=np.int64)
    k = 0
    for y in range(oh):
        for x in range(ow):
            for ct in range(nct):
                wd = words[k]
                k += 1
                for j in range(CT):
                    c = ct * CT + j
                    if c < cout:
                        b = (wd >> (8 * j)) & 0xFF
                        t[y, x, c] = b - 256 if b >= 128 else b
    return t


def pick_shift(rng, layer_total, relu_bypass):
    """Chon requant_shift de ket qua khong bao hoa het (hoac co bao hoa mot phan)."""
    m = int(np.max(np.abs(layer_total))) if layer_total.size else 1
    need = max(m.bit_length() - 7, 0)
    return int(min(31, max(0, need + int(rng.integers(-2, 2)))))


def rand_layer(rng, K, stride, same, cin, cout, H, W, with_skip=False, relu_bypass=0, act_mode="full", wmode="full",
               skip_shift=None, rshift=None, bias_mode="mid"):
    def rnd(shape, mode):
        if mode == "full":
            return rng.integers(-128, 128, size=shape)
        if mode == "relu":
            return rng.integers(0, 128, size=shape)
        if mode == "min":
            return np.full(shape, -128)
        if mode == "max":
            return np.full(shape, 127)
        if mode == "mix":          # cuc tri
            return rng.choice([-128, 127, 0, 1, -1], size=shape)
        raise ValueError(mode)
    x = rnd((H, W, cin), act_mode)
    w = rnd((cout, K, K, cin), wmode)
    if bias_mode == "mid":
        bias = rng.integers(-5000, 5000, size=cout)
    elif bias_mode == "big":
        bias = rng.integers(-2**31, 2**31, size=cout)
    else:
        bias = np.zeros(cout, dtype=np.int64)
    probe = Layer(K, stride, same, cin, cout, H, W, x, w, bias, 0, relu_bypass)
    skip = None
    ss = 0
    if with_skip:
        ss = int(rng.integers(0, 24)) if skip_shift is None else skip_shift
        skip = rng.integers(-128, 128, size=(probe.oh, probe.ow, cout)) if wmode != "min" else rng.choice([-128, 127], size=(probe.oh, probe.ow, cout))
    L = Layer(K, stride, same, cin, cout, H, W, x, w, bias, 0, relu_bypass, skip, ss)
    L.rshift = pick_shift(rng, L.total(), relu_bypass) if rshift is None else rshift
    return L
