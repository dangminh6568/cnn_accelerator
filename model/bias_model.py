"""Golden model cho bias_mem v4.0 (CONVX Spec Muc 6.3, 0.5, 7.3).

Mo hinh muc thanh ghi, chinh xac theo cycle. `None` = "chua biet" (o nho chua duoc nap:
spec Muc 0.5 noi mang nho khong co reset, noi dung khong xac dinh cho den khi duoc nap).
"""

DEPTH = 64
LANES = 8
I32MIN, I32MAX = -(1 << 31), (1 << 31) - 1


class BiasModel:
    def __init__(self):
        self.mem = [None] * DEPTH
        self.reset()

    def reset(self):
        """Reset bat dong bo: con tro ghi, rd_valid, rd_bias ve 0. Bo nho giu nguyen noi dung."""
        self.ptr = 0
        self.rv = 0
        self.rb = [0] * LANES

    def step(self, fs, valid, data, last, rd_en, rd_base):
        """Mot canh len clock (rst_n = 1). Doc dung bo nho TRUOC canh nay (doc khong thay ghi cung cycle)."""
        old = list(self.mem)
        self.rv = 1 if rd_en else 0
        if rd_en:
            self.rb = [old[rd_base + i] if rd_base + i < DEPTH else None for i in range(LANES)]
        if valid:
            self.mem[self.ptr] = data
        if fs:
            self.ptr = 0
        elif valid:
            self.ptr = 0 if last else (self.ptr + 1) % DEPTH

    # --- mo hinh theo dac ta (khong theo cau truc RTL): gia tri bias cua mot lan nap ---
    @staticmethod
    def expect_tile(mem, base):
        return [mem[base + i] if base + i < DEPTH else None for i in range(LANES)]
