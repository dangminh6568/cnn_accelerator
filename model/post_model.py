"""Golden model cho post_processing v4.0 (CONVX Spec Muc 4.2, 6.9).

Viet doc lap voi RTL, dung so nguyen Python (do rong tuy y, khong tran).
Python `>>` tren int am la dich phai so hoc (floor) nen khop Muc 4.4.

Hai cach dien dat doc lap, doi chieu nhau trong test_post_model.py:
  1. txn_expect(): theo giao dich + mooc doc cau hinh tung tang (Muc 6.9).
  2. PostPipe  : theo thanh ghi tung tang (mo ta cua bang tang 1/2/3).
"""

LANES = 8
QBITS = 8
ACC_MAX = 26_214_400            # Muc 4.3: |acc| toi da hop le
INT32_MIN, INT32_MAX = -(1 << 31), (1 << 31) - 1
QMAX, QMIN = (1 << (QBITS - 1)) - 1, -(1 << (QBITS - 1))


def sat(v):
    return max(QMIN, min(QMAX, v))


def skip_term_ref(skip, skip_en, skip_shift):
    return (skip << skip_shift) if skip_en else 0


def sum_ref(acc, bias, skip, skip_en, skip_shift):
    return acc + bias + skip_term_ref(skip, skip_en, skip_shift)


def relu_ref(s, bypass):
    return s if (bypass or s >= 0) else 0


def requant_ref(a, rs):
    return sat(a >> rs)


def lane_ref(acc, bias, skip, skip_en, skip_shift, relu_bypass, requant_shift):
    return requant_ref(relu_ref(sum_ref(acc, bias, skip, skip_en, skip_shift), relu_bypass),
                       requant_shift)


def stage_inputs(hist, m):
    """Giao dich vao o cycle m-3 -> ket qua o cycle m. Tra ve (e, i1, i2) hoac None.
    e  : cycle m-3 (acc, bias, skip, skip_en, skip_shift doc o tang 1)
    i1 : cycle m-2 (relu_bypass doc o tang 2)
    i2 : cycle m-1 (requant_shift doc o tang 3)"""
    e = hist.get(m - 3)
    if e is None or not e["eff"]:
        return None
    return e, hist[m - 2], hist[m - 1]


def txn_expect(hist, m):
    """(valid, [8 lane]) mong doi nhin thay o cycle m."""
    st = stage_inputs(hist, m)
    if st is None:
        return 0, None
    e, i1, i2 = st
    out = [lane_ref(e["acc"][j], e["bias"][j], e["skip"][j] if e["skip"] is not None else 0,
                    e["skip_en"], e["skip_shift"], i1["relu_bypass"], i2["requant_shift"])
           for j in range(LANES)]
    return 1, out


def stage1_expect(hist, m):
    """Gia tri `sum` khi bias_in_done = 1 o cycle m (giao dich cycle m-1)."""
    e = hist.get(m - 1)
    if e is None or not e["eff"]:
        return None
    return [sum_ref(e["acc"][j], e["bias"][j], e["skip"][j] if e["skip"] is not None else 0,
                    e["skip_en"], e["skip_shift"]) for j in range(LANES)]


def stage2_expect(hist, m):
    """Gia tri `relu_out` khi relu_done = 1 o cycle m (giao dich cycle m-2)."""
    e = hist.get(m - 2)
    if e is None or not e["eff"]:
        return None
    i1 = hist[m - 1]
    return [relu_ref(sum_ref(e["acc"][j], e["bias"][j], e["skip"][j] if e["skip"] is not None else 0,
                             e["skip_en"], e["skip_shift"]), i1["relu_bypass"])
            for j in range(LANES)]


class PostPipe:
    """Mo hinh muc thanh ghi: step() = mot canh len clock."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.sum = [0] * LANES
        self.relu = [0] * LANES
        self.q = [0] * LANES
        self.v1 = self.v2 = self.v3 = 0

    def step(self, valid, acc, bias, skip, skip_en, skip_shift, relu_bypass, requant_shift):
        nq = list(self.q)
        if self.v2:
            nq = [requant_ref(self.relu[j], requant_shift) for j in range(LANES)]
        nrelu = list(self.relu)
        if self.v1:
            nrelu = [relu_ref(self.sum[j], relu_bypass) for j in range(LANES)]
        nsum = list(self.sum)
        if valid:
            nsum = [sum_ref(acc[j], bias[j], skip[j] if skip is not None else 0, skip_en, skip_shift)
                    for j in range(LANES)]
        self.v3, self.v2, self.v1 = self.v2, self.v1, 1 if valid else 0
        self.q, self.relu, self.sum = nq, nrelu, nsum
