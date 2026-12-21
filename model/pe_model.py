"""Golden model cho module `pe` (CONVX spec v3.0, Muc 6.5).

Viet doc lap voi RTL, tu cong thuc spec, dung so nguyen Python (khong bit-slice).
Cycle-accurate: moi lan goi `edge()` la mot canh len clk.
"""


class PEModel:
    def __init__(self):
        self.data = 0      # model cua data_out
        self.valid = 0     # model cua valid_out

    def async_reset(self):
        """rst_n ha xuong: dau ra ve 0 ngay lap tuc (REQ-PE-03, Muc 0.5)."""
        self.data = 0
        self.valid = 0

    def edge(self, rst_n, valid_in, weight_in, act_in):
        """Mot canh len clk. weight_in/act_in la so nguyen co dau trong [-128,127]."""
        if not rst_n:
            self.async_reset()
            return
        self.valid = 1 if valid_in else 0
        if valid_in:
            self.data = weight_in * act_in      # so nguyen Python, khong cat bit
        # valid_in = 0: data giu nguyen (kiem mem, REQ-PE-02)


def to_s8(x):
    x &= 0xFF
    return x - 256 if x & 0x80 else x


def to_s16(x):
    x &= 0xFFFF
    return x - 65536 if x & 0x8000 else x
