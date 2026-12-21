#!/usr/bin/env python3
"""Tong hop coverage Verilator (nhieu coverage.dat) theo file + loai: python3 covsum.py file.sv cov1.dat cov2.dat ...  In diem chua phu."""
import sys, re, collections
target = sys.argv[1]
pts = collections.defaultdict(int)
for fn in sys.argv[2:]:
    for ln in open(fn, errors="replace"):
        if not ln.startswith("C '"):
            continue
        key, _, cnt = ln[3:].rpartition("' ")
        f = dict(kv.split("\x02", 1) for kv in key.split("\x01") if "\x02" in kv)
        if target not in f.get("f", ""):
            continue
        pts[(f.get("page", f.get("t", "?")).split("/")[0], f.get("l"), f.get("o", f.get("h", "")), f.get("n", ""))] += int(cnt)
by = collections.defaultdict(lambda: [0, 0])
miss = collections.defaultdict(list)
for (t, l, o, n), c in pts.items():
    by[t][1] += 1
    by[t][0] += c > 0
    if c == 0:
        miss[t].append((l, o))
for t, (h, n) in sorted(by.items()):
    print(f"{t:10s} {h}/{n}")
for t, m in miss.items():
    print(f"  chua phu [{t}]:", sorted(m, key=lambda x: int(x[0] or 0))[:40])
