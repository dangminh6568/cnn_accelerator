"""Tu kiem model accumulator_bank: AccModel (tung canh clk) phai khop group_sums (phat bieu truc tiep) va numpy."""
import random, sys, os
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from accumulator_bank_model import AccModel, group_sums

rng = random.Random(3)
# cuc tri spec: 200 tap x 131072 = 26 214 400
g = [[[131072] * 8 for _ in range(200)]]
assert group_sums(g) == [[26214400] * 8]
for trial in range(300):
    groups = [[[rng.randint(-524288, 524287) for _ in range(8)] for _ in range(rng.randint(1, 12))]
              for _ in range(rng.randint(1, 6))]
    exp = group_sums(groups)
    assert exp == [list(np.array(gr, dtype=np.int64).sum(axis=0)) for gr in groups]
    m = AccModel(); got = []
    for gr in groups:
        for k, t in enumerate(gr):
            if rng.random() < 0.4:      # bong bong valid=0 voi rac
                m.edge(1, 0, [rng.randint(-9, 9) for _ in range(8)], rng.randint(0, 1), rng.randint(0, 1))
                assert m.vout == 0
            m.edge(1, 1, t, 1 if k == 0 else 0, 1 if k == len(gr) - 1 else 0)
            if m.vout: got.append(list(m.out))
            else: assert k != len(gr) - 1
    # lan phat cuoi: dau ra cua tap cuoi xuat hien ngay sau canh -> da bat trong vong lap
    assert got == exp, (trial,)
# reset
m = AccModel(); m.edge(1, 1, [5] * 8, 1, 0); m.edge(0, 1, [5] * 8, 1, 1)
assert m.acc == [0] * 8 and m.vout == 0
print("accumulator_bank_model self-test PASS")
