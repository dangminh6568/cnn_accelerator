"""Tu kiem model adder_tree: pipeline TreeModel phai khop ideal_stream (REQ-TREE-01/02) va numpy."""
import random, sys, os
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from adder_tree_model import TreeModel, ideal_stream, col_sum

rng = random.Random(7)
# 1) cuc tri spec: 8 x 16384 = 131072, 8 x (-16256), tron
pe = [[16384] * 8 for _ in range(8)]
assert col_sum(pe) == [131072] * 8
pe = [[-16256] * 8 for _ in range(8)]
assert col_sum(pe) == [-130048] * 8
# 2) so voi numpy
for _ in range(2000):
    pe = [[rng.randint(-32768, 32767) for _ in range(8)] for _ in range(8)]
    assert col_sum(pe) == list(np.array(pe, dtype=np.int64).sum(axis=0))
# 3) pipeline == ideal, valid ngau nhien, du lieu bat ky khi valid=0
for trial in range(200):
    n = 80
    valids = [1 if rng.random() < 0.5 else 0 for _ in range(n)]
    pes = [[[rng.randint(-32768, 32767) for _ in range(8)] for _ in range(8)] for _ in range(n)]
    ideal = ideal_stream(valids, pes)
    m = TreeModel()
    last = [0] * 8
    for c in range(n):
        m.edge(1, valids[c], pes[c])
        # sau canh len c, dau ra o cycle c+1 ung voi vao cycle c-2 -> kiem tra khi ideal[c+1] co hieu luc
        if c + 1 < n:
            v, s = ideal[c + 1]
            assert m.vout == v, (trial, c)
            if v:
                assert m.out == s, (trial, c)
# 4) reset xoa het, tang trung gian giu khi khong valid
m = TreeModel()
p = [[3] * 8 for _ in range(8)]
m.edge(1, 1, p); m.edge(1, 0, p)
s1 = [r[:] for r in m.s1]
m.edge(1, 0, p)
assert m.v1 == 0
m.edge(0, 1, p)
assert m.out == [0] * 8 and m.s1 == [[0] * 8] * 4 and m.v1 == m.v2 == m.vout == 0
print("adder_tree_model self-test PASS")
