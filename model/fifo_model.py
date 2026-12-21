"""Mo hinh tham chieu output_fifo v4.0 (spec Muc 6.10): hang doi (deque) thuan tuy, KHONG co con tro vong/mang nho nhu RTL.
Moi word 64 bit; lane j o bit [8j +: 8]."""
from collections import deque

DEPTH = 16
PIPE = 9
THRESH = DEPTH - PIPE      # 7
WBITS = 64
WMASK = (1 << WBITS) - 1


class FifoModel:
    def __init__(self):
        self.reset()

    def reset(self):
        self.q = deque()
        self.overflow = 0
        self.clean = True          # chua co word nao duoc ghi ke tu reset/soft_reset: moi o nho = 0

    @property
    def count(self):
        return len(self.q)

    def out(self):
        return dict(valid_out=int(len(self.q) > 0), empty=int(len(self.q) == 0), almost_full=int(len(self.q) >= THRESH),
                    overflow=self.overflow, data=self.q[0] if self.q else None, count=len(self.q))

    def step(self, valid_in, data, ready_out, soft):
        """Mot canh len. Tra ve (wrote, read, rejected)."""
        if soft:
            self.reset()
            return (0, 0, 0)
        n = len(self.q)
        rd = n > 0 and ready_out == 1
        wr = valid_in == 1 and n < DEPTH
        rej = valid_in == 1 and n == DEPTH
        if rej:
            self.overflow = 1
        if rd:
            self.q.popleft()
        if wr:
            self.q.append(data)
            self.clean = False
        return (int(wr), int(rd), int(rej))


def pack(lanes):
    """lanes: list 8 so co dau -> word 64 bit."""
    w = 0
    for j, v in enumerate(lanes):
        w |= (v & 0xFF) << (8 * j)
    return w


def unpack(w):
    return [((w >> (8 * j)) & 0xFF) - (256 if (w >> (8 * j)) & 0x80 else 0) for j in range(8)]
