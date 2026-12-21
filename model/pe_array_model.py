"""Golden model cho module `pe_array` (CONVX spec v3.0, Muc 6.6).

Doc lap voi RTL va doc lap voi model cua `pe`: viet truc tiep tu cong thuc
product_out[i][j] = act_in[i] * weight_in[i][j], so nguyen Python.
Cycle-accurate: moi lan goi `edge()` la mot canh len clk.
"""
N_ROW = 8   # CIN_TILE
N_COL = 8   # COUT_TILE


class PEArrayModel:
    def __init__(self):
        self.prod = [[0] * N_COL for _ in range(N_ROW)]   # model cua product_out
        self.valid = 0                                    # model cua valid_out

    def async_reset(self):
        """rst_n ha xuong: moi lane va valid ve 0 ngay (REQ-PE-03 cho tung PE)."""
        self.prod = [[0] * N_COL for _ in range(N_ROW)]
        self.valid = 0

    def edge(self, rst_n, valid_in, act, weight):
        """Mot canh len clk. act: list 8 int8; weight: list 8 list 8 int8 (co dau)."""
        if not rst_n:
            self.async_reset()
            return
        self.valid = 1 if valid_in else 0
        if valid_in:
            self.prod = [[act[i] * weight[i][j] for j in range(N_COL)] for i in range(N_ROW)]
        # valid_in = 0: prod giu nguyen (kiem mem)

    def flat(self):
        """Gia tri product_out dang so nguyen 1024 bit: lane (8i+j) o bit 16*(8i+j), bu 2."""
        v = 0
        for i in range(N_ROW):
            for j in range(N_COL):
                v |= (self.prod[i][j] & 0xFFFF) << (16 * (8 * i + j))
        return v


def s8(x):
    x &= 0xFF
    return x - 256 if x & 0x80 else x
