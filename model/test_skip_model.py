"""Tu kiem golden model skip_mem: SkipModel (muc thanh ghi) == mo hinh theo dac ta (danh sach word theo layer; lan doc thu k
tra word nap thu k) tren chuoi ngau nhien, cung vi du theo thu tu group (oy, ox, cout_tile) cua Muc 2.2."""
import random
from skip_model import SkipModel

class SpecModel:
    def __init__(self):
        self.words = []       # word nap theo thu tu (sau frame_start / last_in)
        self.k = 0
    def frame_start(self):
        self.words = []; self.k = 0
    def load(self, w, last):
        self.words.append(w)
    def read(self):
        w = self.words[self.k] if self.k < len(self.words) else None
        self.k += 1
        return w

rng = random.Random(11)
n_reads = 0
for trial in range(300):
    m, s = SkipModel(), SpecModel()
    for layer in range(rng.randint(1, 4)):
        m.step(1, 0, 0, 0, 0); s.frame_start()
        n = rng.randint(1, 300)
        for p in range(n):
            w = rng.getrandbits(64)
            m.step(0, 1, w, 1 if p == n - 1 else 0, 0); s.load(w, p == n - 1)
        for _ in range(rng.randint(1, n)):                # doc xen ke cycle ranh
            if rng.random() < 0.3: m.step(0, 0, 0, 0, 0)
            m.step(0, 0, 0, 0, 1)
            assert m.rv == 1 and m.rd == s.read()
            n_reads += 1
    assert m.wptr == 0
# vi du Muc 2.2: group g (oy, ox, cout_tile) <-> word thu g
oh, ow, nc = 4, 3, 2
order = [(oy, ox, ct) for oy in range(oh) for ox in range(ow) for ct in range(nc)]
m = SkipModel(); m.step(1, 0, 0, 0, 0)
for g in range(len(order)):
    m.step(0, 1, 1000 + g, 1 if g == len(order) - 1 else 0, 0)
for g, grp in enumerate(order):
    m.step(0, 0, 0, 0, 1)
    assert m.rd == 1000 + g, grp
print("PASS: skip model self-test (300 chuoi, %d lan doc khop mo hinh theo dac ta; thu tu group)" % n_reads)
