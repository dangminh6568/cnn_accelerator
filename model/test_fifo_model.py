"""Tu kiem mo hinh FIFO: so voi mo hinh con tro vong viet kieu khac (mang + wr/rd ptr) tren chuoi ngau nhien dai."""
import random
from fifo_model import *

class Ring:
    def __init__(self): self.reset()
    def reset(self): self.m=[0]*16; self.w=self.r=self.c=0; self.ov=0
    def step(self, v, d, rdy, soft):
        if soft: self.reset(); return
        rd = self.c>0 and rdy; wr = v and self.c<16
        if v and self.c==16: self.ov=1
        if wr: self.m[self.w]=d; self.w=(self.w+1)%16
        if rd: self.r=(self.r+1)%16
        self.c += wr - rd

rng = random.Random(7)
a, b = FifoModel(), Ring()
n = 0
for it in range(400000):
    p = [0.9, 0.5, 0.1][(it // 20000) % 3]
    v, rdy, soft, d = int(rng.random() < p), int(rng.random() < 1 - p + 0.05), int(rng.random() < 0.002), rng.getrandbits(64)
    a.step(v, d, rdy, soft); b.step(v, d, rdy, soft)
    o = a.out()
    assert o["count"] == b.c and o["overflow"] == b.ov
    if b.c:
        assert o["data"] == b.m[b.r], it
    n += 1
assert unpack(pack([-128, 127, 0, -1, 1, 5, -77, 100])) == [-128, 127, 0, -1, 1, 5, -77, 100]
print(f"PASS: {n} cycle, deque == mang+con tro vong; pack/unpack")
