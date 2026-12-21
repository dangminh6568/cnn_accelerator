"""Test chinh golden model (vplan muc 6): tay + doi chieu numpy tren 65 536 cap."""
import itertools
import numpy as np
from pe_model import PEModel, to_s16

m = PEModel()

# gia tri tay
cases = {(-128, -128): 16384, (-128, 127): -16256, (127, 127): 16129,
         (3, 4): 12, (-3, 4): -12, (3, -4): -12, (-3, -4): 12, (0, 5): 0}
for (w, a), exp in cases.items():
    m.edge(1, 1, w, a)
    assert m.valid == 1 and m.data == exp, (w, a, m.data, exp)

# toan bo 65 536 cap so voi numpy
W = np.arange(-128, 128, dtype=np.int64)
ref = np.outer(W, W)                       # ref[w+128][a+128]
for w, a in itertools.product(range(-128, 128), repeat=2):
    m.edge(1, 1, w, a)
    assert m.data == ref[w + 128][a + 128]
    assert -32768 <= m.data <= 32767       # khong tran 16 bit
    assert to_s16(m.data) == m.data
assert ref.max() == 16384 and ref.min() == -16256   # khop Muc 4.1

# hanh vi valid / reset
m.edge(1, 1, 7, 7)
m.edge(1, 0, 100, 100)
assert m.valid == 0 and m.data == 49       # giu nguyen
m.async_reset()
assert (m.data, m.valid) == (0, 0)
m.edge(1, 1, 2, 3)
m.edge(0, 1, 2, 3)
assert (m.data, m.valid) == (0, 0)
print("model self-test PASS (65536 cap, cuc tri, valid, reset)")
