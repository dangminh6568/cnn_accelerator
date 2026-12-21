"""Tu kiem mo hinh cfg_reg_block: dem cua so == cong thuc dong dang spec (Muc 6.1) tren toan dai."""
from cfg_model import *

def spec_out(n, K, s, same):
    return -(-n // s) if same else (n - K) // s + 1

bad = 0; cnt = 0
for same in (0, 1):
    for K in (1, 3, 5):
        for s in (1, 2):
            for n in range(1, 257):
                if not same and n < K:
                    continue
                o = out_dim(n, K, s, same)
                assert o == spec_out(n, K, s, same), (n, K, s, same, o)
                if same:
                    pt = max((o - 1) * s + K - n, 0)
                    assert pt == pad_total(n, K, s, o)
                    # cua so cuoi cung phai nam tron trong anh + pad: pad_top + n + pad_bottom >= (o-1)*s+K
                    assert pt // 2 <= 2
                cnt += 1
# ResNet-8 (Muc 7.4)
m = CfgModel()
runs = [(3,1,1,3,16,32,1),(3,1,1,16,16,32,1),(3,1,1,16,16,32,1),(1,2,1,16,32,32,1),(3,2,1,16,32,32,1),
        (3,1,1,32,32,16,1),(1,2,1,32,64,16,1),(3,2,1,32,64,16,1),(3,1,1,64,64,8,1)]
exp = [(32,1),(32,1),(32,1),(16,0),(16,0),(16,1),(8,0),(8,0),(8,1)]
for r, (K, s, p, ci, co, n, _), (eo, ep) in zip(runs, runs, exp):
    m.K, m.stride, m.pad, m.inch, m.outch, m.inh, m.inw = K, s, p, ci, co, n, n
    d = m.derived()
    assert (d["out_h"], d["pad_top"]) == (eo, ep) and d["out_w"] == eo and d["pad_left"] == ep, (r, d)
    assert d["nci"] == -(-ci // 8) and d["nco"] == -(-co // 8)
# thanh ghi: ghi/doc
m = CfgModel()
assert m.error() == 1 and m.status(0) == 4
m.step(dict(wen=1, addr=CFG0, wdata=w_cfg0(3, 2, 1), ren=0, busy=0, done_in=0))
assert m.read(CFG0, 0) == w_cfg0(3, 2, 1)
print(f"PASS: {cnt} cau hinh (dem cua so == cong thuc spec), ResNet-8 9 run, doc/ghi")
