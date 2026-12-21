"""Tu kiem golden model bias_mem: so voi mo hinh doc lap theo dac ta (danh sach Python)."""
import random
from bias_model import *


def spec_model(ops):
    """Mo hinh THEO DAC TA, viet khac cau truc: giu danh sach cac lan nap + con tro, khong mo phong thanh ghi.
    ops: danh sach (fs, valid, data, last, rd_en, rd_base) moi cycle. Tra ve [(rd_valid, rd_bias)] quan sat o moi cycle."""
    mem = {}
    ptr = 0
    out = []
    prev_valid, prev_bias = 0, [0] * 8
    for fs, valid, data, last, rd_en, rd_base in ops:
        # dau ra quan sat o cycle nay = ket qua cua cycle truoc
        out.append((prev_valid, list(prev_bias)))
        snapshot = dict(mem)                     # REQ-BMEM-04: doc thay trang thai truoc cycle nay
        nb = list(prev_bias)
        if rd_en:
            nb = [snapshot.get(rd_base + i) if rd_base + i < 64 else None for i in range(8)]
        prev_valid, prev_bias = (1 if rd_en else 0), nb
        if valid:
            mem[ptr] = data
        if fs:
            ptr = 0
        elif valid:
            ptr = 0 if last else (ptr + 1) % 64
    out.append((prev_valid, list(prev_bias)))
    return out


def main():
    r = random.Random(3)
    for trial in range(300):
        m = BiasModel()
        ops, got = [], []
        for _ in range(400):
            fs = int(r.random() < 0.03)
            valid = int(r.random() < 0.5) and not fs
            rd_en = int(r.random() < 0.4) and not valid
            op = (fs, valid, r.randint(I32MIN, I32MAX), int(r.random() < 0.1), rd_en,
                  r.choice([0, 8, 16, 56, r.randint(0, 63)]))
            ops.append(op)
        for op in ops:
            got.append((m.rv, list(m.rb)))
            m.step(*op)
        got.append((m.rv, list(m.rb)))
        exp = spec_model(ops)
        assert got == exp, (trial,)
    # vi du tay
    m = BiasModel()
    for k in range(64):
        m.step(0, 1, k * 10 - 300, 1 if k == 63 else 0, 0, 0)
    assert m.ptr == 0 and m.mem[63] == 330
    m.step(0, 0, 0, 0, 1, 56)
    assert m.rv == 1 and m.rb == [m.mem[56 + i] for i in range(8)]
    m.step(0, 0, 0, 0, 1, 57)                    # ngoai hop dong: lane 7 -> chi so 64
    assert m.rb[:7] == [m.mem[57 + i] for i in range(7)] and m.rb[7] is None
    # doc cung cycle ghi thay gia tri cu
    m.step(0, 1, 999, 0, 1, 0)
    assert m.rb[0] == -300 and m.mem[0] == 999
    print("PASS: bias model self-test (300 chuoi ngau nhien so voi mo hinh theo dac ta, vi du tay)")


if __name__ == "__main__":
    main()
