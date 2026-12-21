"""Golden model cho skip_mem v4.0 (CONVX Spec Muc 6.12, 2.4, 0.5, DR-04).

Muc thanh ghi, chinh xac theo cycle. `None` = o nho chua biet (Muc 0.5). Co HAI con tro: ghi (wptr) va doc (rptr);
doc tuan tu: lan rd_en thu k (tinh tu frame_start/reset) tra word o dia chi k (REQ-SKIP-04, 06)."""

DEPTH = 2048
WBITS = 64
WMASK = (1 << WBITS) - 1
AMASK = DEPTH - 1


class SkipModel:
    def __init__(self):
        self.mem = [None] * DEPTH
        self.reset()

    def reset(self):
        """Reset bat dong bo: wptr, rptr, rd_valid, rd_data ve 0. Bo nho giu noi dung."""
        self.wptr = 0
        self.rptr = 0
        self.rv = 0
        self.rd = 0

    def step(self, fs, valid, data, last, rd_en):
        """Mot canh len clock (rst_n = 1). Doc dung bo nho TRUOC canh nay."""
        self.rv = 1 if rd_en else 0
        if rd_en:
            self.rd = self.mem[self.rptr]
        if valid:
            self.mem[self.wptr] = data
        if fs:
            self.wptr = 0
        elif valid:
            self.wptr = 0 if last else (self.wptr + 1) & AMASK
        if fs:
            self.rptr = 0
        elif rd_en:
            self.rptr = (self.rptr + 1) & AMASK
