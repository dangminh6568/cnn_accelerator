"""Loc coverage.dat cua Verilator: chi lay file rtl/pe.sv, in tong ket line/branch/toggle va diem bang 0."""
import re, sys, collections
path = sys.argv[1]
rows = []
for ln in open(path, errors="ignore"):
    m = re.match(r"C '(.*)' (\d+)\s*$", ln.rstrip("\n"))
    if not m: continue
    key, cnt = m.group(1), int(m.group(2))
    if "rtl/pe.sv" not in key: continue
    page = re.search(r"page\x02?v_(\w+)/", key) or re.search(r"pagev_(\w+)/", key)
    kind = page.group(1) if page else "?"
    rows.append((kind, key, cnt))
tot = collections.Counter(); hit = collections.Counter()
for k, key, c in rows:
    tot[k] += 1; hit[k] += (c > 0)
for k in sorted(tot):
    print(f"{k:8s} {hit[k]}/{tot[k]} ({100*hit[k]/tot[k]:.1f}%)")
miss = [(k, key) for k, key, c in rows if c == 0]
print(f"MISS={len(miss)}")
for k, key in miss: print("  ", k, key[:120])
