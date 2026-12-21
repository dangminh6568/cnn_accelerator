"""Golden model doc lap cho `adder_tree`, cycle-accurate, dung so nguyen Python (khong cat bit).
Viet tu spec Muc 6.7 (REQ-TREE-01..03), KHONG doc RTL de suy ra hanh vi.
Hai cach viet, doi chieu nhau o test_adder_tree_model.py:
  - TreeModel      : mo hinh pipeline 3 tang, giu trang thai tung tang (de so sanh tang trung gian).
  - ideal_stream   : phat bieu truc tiep REQ-TREE-01/02: ra[N+3] = sum cot cua vao[N], valid tre 3.
Quy uoc: pe[i][j], i = hang (cin lane), j = cot (cout lane); tong theo i, cho tung cot j.
"""
COLS = 8
ROWS = 8


def col_sum(pe):
    return [sum(pe[i][j] for i in range(ROWS)) for j in range(COLS)]


class TreeModel:
    def __init__(self):
        self.reset()

    def reset(self):
        self.s1 = [[0] * COLS for _ in range(4)]
        self.s2 = [[0] * COLS for _ in range(2)]
        self.out = [0] * COLS
        self.v1 = self.v2 = self.vout = 0
        # 'fresh' = gia tri tang con la mac dinh sau reset (spec khong noi du lieu reset ve 0: Q-TREE-01)
        self.fresh1 = self.fresh2 = self.freshO = True

    def edge(self, rst_n, valid_in, pe):
        """Mot canh len clk. pe[i][j] la so nguyen (co dau)."""
        if not rst_n:
            self.reset(); return
        n_s1, n_s2, n_out = self.s1, self.s2, self.out
        f1, f2, fo = self.fresh1, self.fresh2, self.freshO
        if valid_in:
            n_s1 = [[pe[2 * k][j] + pe[2 * k + 1][j] for j in range(COLS)] for k in range(4)]
            f1 = False
        if self.v1:
            n_s2 = [[self.s1[2 * k][j] + self.s1[2 * k + 1][j] for j in range(COLS)] for k in range(2)]
            f2 = False
        if self.v2:
            n_out = [self.s2[0][j] + self.s2[1][j] for j in range(COLS)]
            fo = False
        self.vout, self.v2, self.v1 = self.v2, self.v1, 1 if valid_in else 0
        self.s1, self.s2, self.out = n_s1, n_s2, n_out
        self.fresh1, self.fresh2, self.freshO = f1, f2, fo


def ideal_stream(valids, pes, depth=3):
    """REQ-TREE-01/02 truc tiep: tra ve danh sach (valid_out, out_sums|None) o moi cycle, khong reset."""
    res = []
    for n in range(len(valids)):
        k = n - depth
        if k >= 0 and valids[k]:
            res.append((1, col_sum(pes[k])))
        else:
            res.append((0, None))
    return res
