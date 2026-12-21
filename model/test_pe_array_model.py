"""Tu kiem model pe_array: tay + numpy + doi chieu voi mang 64 PEModel (hai cai dat doc lap)."""
import random
import numpy as np
from pe_array_model import PEArrayModel, N_ROW, N_COL
from pe_model import PEModel

rnd = random.Random(7)

# 1) gia tri tay: dau van tay
act = [2 * i + 3 for i in range(8)]
w = [[8 * i + j + 1 for j in range(8)] for i in range(8)]
m = PEArrayModel()
m.edge(1, 1, act, w)
assert m.valid == 1
for i in range(8):
    for j in range(8):
        assert m.prod[i][j] == (2 * i + 3) * (8 * i + j + 1)
assert len({m.prod[i][j] for i in range(8) for j in range(8)}) == 64   # dau van tay: 64 tich khac nhau

# 2) cuc tri
m.edge(1, 1, [-128] * 8, [[-128] * 8 for _ in range(8)])
assert all(m.prod[i][j] == 16384 for i in range(8) for j in range(8))
m.edge(1, 1, [-128] * 8, [[127] * 8 for _ in range(8)])
assert all(m.prod[i][j] == -16256 for i in range(8) for j in range(8))

# 3) doi chieu numpy.outer-kieu (broadcast theo hang) va mang 64 PEModel, 20000 chu ky ngau nhien co reset
m = PEArrayModel()
pes = [[PEModel() for _ in range(8)] for _ in range(8)]
for n in range(20000):
    rst = 0 if rnd.random() < 0.02 else 1
    v = 1 if rnd.random() < 0.6 else 0
    a = [rnd.randint(-128, 127) for _ in range(8)]
    ww = [[rnd.randint(-128, 127) for _ in range(8)] for _ in range(8)]
    m.edge(rst, v, a, ww)
    for i in range(8):
        for j in range(8):
            pes[i][j].edge(rst, v, ww[i][j], a[i])
            assert (m.prod[i][j], m.valid) == (pes[i][j].data, pes[i][j].valid), (n, i, j)
    if rst and v:
        ref = (np.array(a, dtype=np.int64)[:, None] * np.array(ww, dtype=np.int64))
        assert (np.array(m.prod) == ref).all()

# 4) flat(): dong goi lane
m.edge(1, 1, [1] * 8, [[-1] * 8 for _ in range(8)])
assert m.flat() == (1 << 1024) - 1            # -1 o moi lane 16 bit
m.async_reset()
assert m.flat() == 0 and m.valid == 0
print("pe_array model self-test PASS (dau van tay, cuc tri, 64 PEModel, numpy, flat)")
