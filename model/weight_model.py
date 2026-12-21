"""Golden model cho weight_mem v4.0 (CONVX Spec Muc 6.2, 2.3, 2.4, 0.5, 7.3).

Mo hinh muc thanh ghi, chinh xac theo cycle. `None` = "chua biet" (o nho chua duoc nap, Spec Muc 0.5).
Tu 'tap' (ct, ky, kx, cit) -> dia chi theo Muc 2.3; thu tu nap = thu tu duyet cout_tile -> ky -> kx -> cin_tile.
"""

DEPTH = 1600
WBITS = 512
WMASK = (1 << WBITS) - 1
AMASK = (1 << 11) - 1          # ADDR_W = 11


def addr_formula(ct, ky, kx, cit, K, ncin):
    """Muc 2.3: weight_addr = ((cout_tile*K + ky)*K + kx)*num_cin_tiles + cin_tile (khong cat)."""
    return ((ct * K + ky) * K + kx) * ncin + cit


def enum_taps(K, ncin, ncout):
    """Thu tu nap cua mot layer (Muc 2.3/2.4): tap thu p cua danh sach la word nap thu p."""
    return [(ct, ky, kx, c) for ct in range(ncout) for ky in range(K) for kx in range(K) for c in range(ncin)]


class WeightModel:
    def __init__(self):
        self.mem = [None] * DEPTH
        self.reset()

    def reset(self):
        """Reset bat dong bo: con tro ghi, cau hinh da chot, rd_valid, rd_data ve 0. Bo nho giu noi dung."""
        self.ptr = 0
        self.k = 0
        self.ncin = 0
        self.rv = 0
        self.rd = 0          # 512-bit word dang chot (None = chua biet)

    def rd_addr(self, ct, ky, kx, cit):
        return addr_formula(ct, ky, kx, cit, self.k, self.ncin) & AMASK

    def step(self, fs, cfgk, cfgn, valid, data, last, rd_en, ct, ky, kx, cit):
        """Mot canh len clock (rst_n = 1). Doc dung bo nho va cau hinh TRUOC canh nay."""
        self.rv = 1 if rd_en else 0
        if rd_en:
            a = self.rd_addr(ct, ky, kx, cit)
            self.rd = self.mem[a] if a < DEPTH else None
        if valid and self.ptr < DEPTH:
            self.mem[self.ptr] = data
        if fs:
            self.ptr = 0
        elif valid:
            self.ptr = 0 if last else (self.ptr + 1) & AMASK
        if fs:
            self.k = cfgk
            self.ncin = cfgn
