"""Tu kiem mo hinh control_fsm: (1) giai ma n == thu tu vong lap long nhau cua Muc 2.2 (itertools);
(2) mo hinh chay thang chuoi tap + co first/last tre PIPE cycle so voi vong lap lam tay."""
import itertools, random
from fsm_model import *

n_cfg = n_tap = 0
for K in (1, 3, 5):
    for ncin in range(1, 9):
        for ncout in range(1, 9):
            for oh, ow in ((1, 1), (2, 3), (3, 2)):
                c = Cfg(K, ncin, ncout, oh, ow)
                seq = list(itertools.product(range(oh), range(ow), range(ncout), range(K), range(K), range(ncin)))
                assert len(seq) == c.total
                for n, t in enumerate(seq):
                    assert c.decode(n) == t, (c, n)
                assert c.decode(c.total) == (oh, 0, 0, 0, 0, 0)
                n_cfg += 1
                n_tap += len(seq)

rng = random.Random(1)
n_chk = 0
for trial in range(300):
    c = Cfg(rng.choice((1, 3, 5)), rng.randint(1, 8), rng.randint(1, 8), rng.randint(1, 3), rng.randint(1, 4), rng.randint(0, 1))
    m = FsmModel()
    I = dict(fs=1, wld=0, bld=0, sld=0, wr=1, af=0, cfg=c)
    m.step(I)
    assert m.st == LW
    for k, nm in enumerate(("wld", "bld", "sld")):
        if nm == "sld" and not c.skip:
            break
        for _ in range(rng.randint(0, 3)):
            m.step(dict(I, fs=0))
        m.step(dict(I, fs=0, **{nm: 1}))
    assert m.st == RUN
    seq = iter(itertools.product(range(c.oh), range(c.ow), range(c.ncout), range(c.K), range(c.K), range(c.ncin)))
    hist = {}
    cyc = 0
    while m.st == RUN:
        I = dict(fs=0, wld=0, bld=0, sld=0, wr=int(rng.random() < 0.7), af=int(rng.random() < 0.3), cfg=c)
        o = m.comb(I)
        if o["tap"]:
            t = next(seq)
            assert o["view"] == t, (o["view"], t)
            hist[cyc] = (int(t[3] == 0 and t[4] == 0 and t[5] == 0), int(t[3] == c.K - 1 and t[4] == c.K - 1 and t[5] == c.ncin - 1), t[2])
        e = hist.get(cyc - PIPE, (0, 0, 0))
        assert (o["first"], o["last"]) == e[:2], (cyc,)
        if e[1]:
            assert o["bias_base"] == e[2] * 8
        m.step(I)
        cyc += 1
        n_chk += 1
    assert next(seq, None) is None
    for _ in range(PIPE + 12):
        I = dict(fs=0, wld=0, bld=0, sld=0, wr=1, af=0, cfg=c)
        o = m.comb(I)
        e = hist.get(cyc - PIPE, (0, 0, 0))
        assert (o["first"], o["last"]) == e[:2]
        m.step(I)
        cyc += 1
    assert m.st == IDLE
print(f"PASS: fsm model self-test ({n_cfg} cau hinh, {n_tap} tap giai ma khop vong lap long nhau; 300 layer chay, {n_chk} cycle RUN, co first/last tre {PIPE})")
