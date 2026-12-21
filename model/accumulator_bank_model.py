"""Golden model doc lap cho `accumulator_bank`, cycle-accurate, so nguyen Python (khong cat bit).
Viet tu spec Muc 6.8 (REQ-ACC-01..04), KHONG suy tu RTL. Cong thuc truc tiep cho mot group:
    acc_out cua group = tong tree_in cac tap trong group (first_in danh dau tap dau, last_in tap cuoi)."""
COLS = 8


class AccModel:
    def __init__(self):
        self.reset()

    def reset(self):
        self.acc = [0] * COLS          # acc_reg
        self.out = [0] * COLS          # acc_out
        self.vout = 0
        self.fresh_acc = True          # chua co tap valid nao ke tu reset (spec khong noi acc_reg ve 0: Q-ACC-01)
        self.fresh_out = True

    def edge(self, rst_n, valid, tree, first, last):
        if not rst_n:
            self.reset(); return
        n_acc, n_out, n_v = self.acc, self.out, 0
        if valid:
            base = [0] * COLS if first else self.acc
            n_acc = [base[j] + tree[j] for j in range(COLS)]            # REQ-ACC-01
            self.fresh_acc = False
            if last:                                                    # REQ-ACC-02 / 03
                n_out = [(0 if first else self.acc[j]) + tree[j] for j in range(COLS)]
                n_v = 1
                self.fresh_out = False
        self.acc, self.out, self.vout = n_acc, n_out, n_v


def group_sums(groups):
    """Phat bieu truc tiep REQ-ACC-02: moi group (list cac tap, moi tap 8 so) -> tong tung cot."""
    return [[sum(t[j] for t in g) for j in range(COLS)] for g in groups]
