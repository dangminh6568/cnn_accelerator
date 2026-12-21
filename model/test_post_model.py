"""Tu kiem golden model post_processing (chay truoc khi tin vao scoreboard)."""
import random
import numpy as np
from post_model import *


def np_ref(acc, bias, skip, skip_en, ss, byp, rs):
    """Cai dat doc lap bang numpy int64 (right_shift tren so co dau = so hoc)."""
    acc, bias, skip = (np.asarray(x, dtype=np.int64) for x in (acc, bias, skip))
    s = acc + bias + np.where(skip_en, np.left_shift(skip, ss), 0)
    act = np.where(byp | (s >= 0), s, 0)
    sh = np.right_shift(act, rs)
    return np.clip(sh, QMIN, QMAX)


def main():
    rng = np.random.default_rng(1)
    # 1. vi du tay (Muc 4.4)
    assert lane_ref(-1, 0, 0, 0, 0, 1, 1) == -1          # -1 >>> 1 = -1 (floor)
    assert lane_ref(-1, 0, 0, 0, 0, 0, 0) == 0           # ReLU
    assert lane_ref(127, 0, 0, 0, 0, 0, 0) == 127 and lane_ref(128, 0, 0, 0, 0, 0, 0) == 127
    assert lane_ref(-128, 0, 0, 0, 0, 1, 0) == -128 and lane_ref(-129, 0, 0, 0, 0, 1, 0) == -128
    assert lane_ref(5, 0, 3, 1, 4, 0, 0) == 53           # 5 + (3<<4)
    assert lane_ref(5, 0, 99, 0, 4, 0, 0) == 5           # skip_en=0 bo qua skip

    # 2. ngan sach bit (Muc 4.3): 33 bit co dau khong tran khi |acc| <= ACC_MAX
    hi = ACC_MAX + INT32_MAX + 127 * (1 << 23)
    lo = -ACC_MAX + INT32_MIN - 128 * (1 << 23)
    assert hi < (1 << 32) and lo > -(1 << 32), (hi, lo)
    assert (hi, lo) == (3_239_051_263, -3_247_439_872)

    # 3. model Python == numpy tren 2e6 mau + vet can skip x shift
    n = 2_000_000
    acc = rng.integers(-ACC_MAX, ACC_MAX + 1, n)
    bias = rng.integers(INT32_MIN, INT32_MAX + 1, n)
    skip = rng.integers(-128, 128, n)
    se = rng.integers(0, 2, n).astype(bool)
    ss = rng.integers(0, 24, n)
    byp = rng.integers(0, 2, n).astype(bool)
    rs = rng.integers(0, 32, n)
    ref = np_ref(acc, bias, skip, se, ss, byp, rs)
    for k in rng.integers(0, n, 20000):
        assert lane_ref(int(acc[k]), int(bias[k]), int(skip[k]), bool(se[k]), int(ss[k]),
                        bool(byp[k]), int(rs[k])) == ref[k]
    for skp in range(-128, 128):
        for sh in range(24):
            for rsv in (0, 7, 23, 31):
                a = np_ref([1000], [-5], [skp], True, sh, True, rsv)[0]
                assert a == lane_ref(1000, -5, skp, 1, sh, 1, rsv)

    # 4. PostPipe (muc thanh ghi) == txn_expect (muc giao dich), co reset ngau nhien
    r = random.Random(7)
    pipe, hist = PostPipe(), {}
    cnt_valid = 0
    for m in range(60000):
        # quan sat o dau cycle m
        v, out = txn_expect(hist, m)
        assert pipe.v3 == v, (m, pipe.v3, v)
        if v:
            assert pipe.q == out, m
            cnt_valid += 1
        if hist.get(m - 1) is not None and hist[m - 1]["eff"]:
            assert pipe.v1 == 1 and pipe.sum == stage1_expect(hist, m)
        else:
            assert pipe.v1 == 0
        if hist.get(m - 2) is not None and hist[m - 2]["eff"]:
            assert pipe.v2 == 1 and pipe.relu == stage2_expect(hist, m)
        else:
            assert pipe.v2 == 0
        rst = r.random() < 0.01
        inp = dict(valid=r.random() < 0.6,
                   acc=[r.randint(-ACC_MAX, ACC_MAX) for _ in range(8)],
                   bias=[r.randint(INT32_MIN, INT32_MAX) for _ in range(8)],
                   skip=[r.randint(-128, 127) for _ in range(8)],
                   skip_en=r.randint(0, 1), skip_shift=r.randint(0, 23),
                   relu_bypass=r.randint(0, 1), requant_shift=r.randint(0, 31))
        if rst:                       # reset bat dong bo: huy moi giao dich dang bay
            pipe.reset()
            for h in hist.values():
                h["eff"] = False
            inp["valid"] = False
        inp["eff"] = bool(inp["valid"])
        hist[m] = inp
        if not rst:
            pipe.step(inp["valid"], inp["acc"], inp["bias"], inp["skip"], inp["skip_en"],
                      inp["skip_shift"], inp["relu_bypass"], inp["requant_shift"])
        hist.pop(m - 6, None)
    assert cnt_valid > 10000
    print("PASS: model self-test (vi du tay, ngan sach bit, numpy 2e6 mau, PostPipe vs txn_expect 60000 cycle)")


if __name__ == "__main__":
    main()
