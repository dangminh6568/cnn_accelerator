"""Self-test mo hinh line_buffer: (1) ideal_tap == numpy zero-pad; (2) LbModel khop ideal khi window_ready duoc tinh KHONG tre (K = 1, 3, 5);
(3) LbModel khop ideal khi dung window_ready co tre theo spec cho K = 3, 5 va (co chu y) LOI cho K = 1 (day la OI-02 o muc mo hinh)."""
import random
import numpy as np
from lbuf_model import *

rng = random.Random(7)


def mkimg(H, W):
    return [[rng.getrandbits(512) for _ in range(W)] for _ in range(H)]


def run(K, stride, same, H, W, lag):
    d = derive(K, stride, same, H, W)
    cfg = dict(K=K, H=H, W=W, stride=stride, pad_top=d["pad_top"], pad_left=d["pad_left"])
    img = mkimg(H, W)
    m = LbModel()
    taps = [(oy, ox, ky, kx, t) for oy in range(d["out_h"]) for ox in range(d["out_w"]) for ky in range(K) for kx in range(K) for t in range(2)]
    I0 = dict(frame_start=1, cfg=cfg, valid_in=0, data=0, rd_en=0, oy=0, ox=0, ky=0, kx=0, cin=0)
    m.step(I0)
    px, i, bad, stale_seen = 0, 0, 0, 0
    exp = None
    for cyc in range(200000):
        # kiem tra tap truoc
        if exp is not None and m.bv:
            if m.rd != exp:
                bad += 1
        exp = None
        I = dict(frame_start=0, cfg=cfg, valid_in=0, data=0, rd_en=0, oy=0, ox=0, ky=0, kx=0, cin=0)
        if px < H * W:
            I["valid_in"], I["data"] = 1, img[px // W][px % W]
        if i < len(taps) and cyc >= 3:   # FSM: frame_start -> LOAD_WEIGHT -> LOAD_BIAS -> RUN >= 3 cycle
            oy, ox, ky, kx, t = taps[i]
            I.update(oy=oy, ox=ox, ky=ky, kx=kx, cin=t)
            oys = oy * stride
            need = (H + d["pad_top"]) if (oys + K - 1 - d["pad_top"] > H - 1) else oys + K
            ready = m.window_ready() if lag else (m.wrow >= need)
            if ready:
                I["rd_en"] = 1
                exp = ideal_tap(img, cfg, oy, ox, ky, kx, t)
                i += 1
        if I["valid_in"] and m.ready_in():
            px += 1
        m.step(I)
        if i == len(taps) and exp is None and px == H * W:
            m.step(dict(I, rd_en=0, valid_in=0))
            break
    return bad


tot = 0
for K in (1, 3, 5):
    for stride in (1, 2):
        for same in (0, 1):
            for H, W in ((1, 1), (2, 3), (5, 5), (6, 4), (9, 7), (12, 3), (3, 12)):
                if not same and (H < K or W < K):
                    continue
                if run(K, stride, same, H, W, lag=False) != 0:
                    raise SystemExit(f"FAIL ideal-window K{K} s{stride} same{same} {H}x{W}")
                b = run(K, stride, same, H, W, lag=True)
                if K != 1 and b:
                    raise SystemExit(f"FAIL lag K{K} s{stride} same{same} {H}x{W} bad={b}")
                if K == 1 and b:
                    tot += 1
# ideal_tap so voi numpy
for _ in range(300):
    K, stride, same = rng.choice((1, 3, 5)), rng.choice((1, 2)), rng.choice((0, 1))
    H, W = rng.randint(max(1, K if not same else 1), 11), rng.randint(max(1, K if not same else 1), 11)
    d = derive(K, stride, same, H, W)
    cfg = dict(K=K, H=H, W=W, stride=stride, pad_top=d["pad_top"], pad_left=d["pad_left"])
    img = mkimg(H, W)
    arr = np.zeros((H + 8 + 8, W + 8 + 8), dtype=object)
    arr[:] = 0
    for r in range(H):
        for c in range(W):
            arr[8 + r][8 + c] = img[r][c]
    for oy in range(d["out_h"]):
        for ox in range(d["out_w"]):
            for ky in range(K):
                for kx in range(K):
                    p = arr[8 + oy * stride + ky - d["pad_top"]][8 + ox * stride + kx - d["pad_left"]]
                    assert ideal_tap(img, cfg, oy, ox, ky, kx, 3) == tile(int(p), 3)
print(f"PASS: ideal==numpy; model==ideal khi khong tre (K=1,3,5); co tre: K=3,5 dung, K=1 sai o {tot} cau hinh (OI-02 muc mo hinh)")
