"""Tu kiem golden model he thong: so voi vong lap long nhau viet THANG tu Muc 2.2 (khong dung einsum)."""
import numpy as np
from top_model import *


def naive(L):
    out = np.zeros((L.oh, L.ow, L.cout), dtype=np.int64)
    for oy in range(L.oh):
        for ox in range(L.ow):
            for co in range(L.cout):
                acc = 0
                for ky in range(L.K):
                    for kx in range(L.K):
                        for ci in range(L.cin):
                            r, c = oy * L.stride + ky - L.pt, ox * L.stride + kx - L.pl
                            a = int(L.x[r, c, ci]) if (0 <= r < L.H and 0 <= c < L.W) else 0
                            acc += a * int(L.w[co, ky, kx, ci])
                s = acc + int(L.bias[co]) + ((int(L.skip[oy, ox, co]) << L.skip_shift) if L.skip is not None else 0)
                if not L.relu_bypass and s < 0:
                    s = 0
                sh = s >> L.rshift if s >= 0 else -((-s + (1 << L.rshift) - 1) >> L.rshift)   # floor khong dung >> am
                out[oy, ox, co] = max(-128, min(127, sh))
    return out


def main():
    rng = np.random.default_rng(7)
    n = 0
    for K in (1, 3, 5):
        for st in (1, 2):
            for same in (0, 1):
                for _ in range(6):
                    H, W = int(rng.integers(K, 12)), int(rng.integers(K, 12))
                    cin, cout = int(rng.integers(1, 20)), int(rng.integers(1, 20))
                    L = rand_layer(rng, K, st, same, cin, cout, H, W, with_skip=bool(rng.integers(0, 2)), relu_bypass=int(rng.integers(0, 2)))
                    assert (naive(L) == L.out()).all(), (K, st, same, H, W)
                    ow = L.out_words()
                    t = words_to_tensor(ow, L.oh, L.ow, L.cout)
                    assert (t == L.out()).all()
                    assert len(ow) == L.n_out_words() and len(L.weight_words()) == L.ncout * K * K * L.ncin
                    n += 1
    # SAME stride 2, 3x3, anh chan: chi pad duoi/phai (QC-06)
    L = rand_layer(rng, 3, 2, 1, 4, 4, 8, 8)
    assert (L.pt, L.pl, L.oh, L.ow) == (0, 0, 4, 4)
    L = rand_layer(rng, 3, 2, 1, 4, 4, 7, 7)
    assert (L.pt, L.pl, L.oh, L.ow) == (1, 1, 4, 4)
    L = rand_layer(rng, 5, 1, 1, 4, 4, 9, 9)
    assert (L.pt, L.pl) == (2, 2)
    # floor am: -1 >>> 1 = -1 (REQ-POST-11)
    assert (-1 >> 1) == -1
    # bang 1.4.2: cycle ly tuong 206 848
    rn = [(3, 1, 3, 16, 32, 32), (3, 1, 16, 16, 32, 32), (3, 1, 16, 16, 32, 32), (1, 2, 16, 32, 32, 32), (3, 2, 16, 32, 32, 32),
          (3, 1, 32, 32, 16, 16), (1, 2, 32, 64, 16, 16), (3, 2, 32, 64, 16, 16), (3, 1, 64, 64, 8, 8)]
    tot = 0
    for K, st, cin, cout, H, W in rn:
        L = Layer(K, st, 1, cin, cout, H, W, np.zeros((H, W, cin), int), np.zeros((cout, K, K, cin), int), np.zeros(cout, int), 0)
        tot += L.n_taps()
    assert tot == 206848, tot
    print(f"PASS: top model self-test ({n} layer ngau nhien == vong lap long nhau; ResNet-8 {tot} tap)")


main()
