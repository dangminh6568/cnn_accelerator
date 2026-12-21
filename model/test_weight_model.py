"""Tu kiem golden model weight_mem: (1) cong thuc dia chi == thu tu nap (liet ke long nhau, doc lap voi cong thuc);
(2) WeightModel (muc thanh ghi) == mo hinh theo dac ta (danh sach word theo layer) tren chuoi ngau nhien."""
import random
from weight_model import WeightModel, DEPTH, addr_formula, enum_taps

# (1) cong thuc == thu tu liet ke, voi moi (K, ncin, ncout) trong pham vi
n_checked = 0
for K in (1, 3, 5):
    for ncin in range(1, 9):
        for ncout in range(1, 9):
            for p, (ct, ky, kx, c) in enumerate(enum_taps(K, ncin, ncout)):
                assert addr_formula(ct, ky, kx, c, K, ncin) == p, (K, ncin, ncout, ct, ky, kx, c)
                n_checked += 1
assert addr_formula(7, 4, 4, 7, 5, 8) == DEPTH - 1       # dia chi lon nhat = 1599
print("dia chi lon nhat =", DEPTH - 1, "; so tap kiem:", n_checked)


# (2) mo hinh theo dac ta: bo nho phang + ban do tap -> chi so, khong mo phong thanh ghi
class SpecModel:
    def __init__(self):
        self.mem = {}          # chi so -> word
        self.ptr = 0
        self.layer = None

    def frame_start(self, K, ncin):
        self.ptr = 0
        self.layer = (K, ncin)

    def load(self, word, last):
        self.mem[self.ptr] = word
        self.ptr = 0 if last else self.ptr + 1

    def read(self, ct, ky, kx, cit):
        K, ncin = self.layer
        idx = ((ct * K + ky) * K + kx) * ncin + cit
        return self.mem.get(idx)


rng = random.Random(7)
n_reads = 0
for trial in range(300):
    wm, sm = WeightModel(), SpecModel()
    for layer in range(rng.randint(1, 4)):
        K, ncin, ncout = rng.choice((1, 3, 5)), rng.randint(1, 8), rng.randint(1, 8)
        wm.step(1, K, ncin, 0, 0, 0, 0, 0, 0, 0, 0)
        sm.frame_start(K, ncin)
        n = ncout * K * K * ncin
        for p in range(n):
            w = rng.getrandbits(512)
            last = 1 if p == n - 1 else 0
            wm.step(0, 0, 0, 1, w, last, 0, 0, 0, 0, 0)
            sm.load(w, last)
        for _ in range(20):
            t = (rng.randrange(ncout), rng.randrange(K), rng.randrange(K), rng.randrange(ncin))
            wm.step(0, 0, 0, 0, 0, 0, 1, *t)
            assert wm.rv == 1 and wm.rd == sm.read(*t), (K, ncin, ncout, t)
            n_reads += 1
        assert wm.ptr == 0
print("PASS: weight model self-test (cong thuc == thu tu nap; 300 chuoi, %d lan doc khop mo hinh theo dac ta)" % n_reads)
