"""Loc coverage.dat cua Verilator theo ten file RTL, in tong ket line/branch/toggle va liet ke diem bang 0.
LUU Y (da kiem tra tren coverage.dat): Verilator GOP coverage cua moi instance cung module (vi du
'row[*].u_pe' = 64 PE thanh mot bo diem), nen 100% chi noi rang MOI DIEM duoc MOT PE NAO DO cham, KHONG
chung minh tung PE. Verilator cung khong tao toggle cho mang rong (weight_in, product_out cua pe_array).
Can bang chung theo tung PE thi dung functional coverage (COV-A1..A3) va bo dem toggle trong tb_pe_array.sv.
usage: cov_report.py coverage.dat rtl/pe_array.sv rtl/pe.sv ..."""
import re, sys, collections

path, files = sys.argv[1], sys.argv[2:]
rows = []
for ln in open(path, errors="ignore"):
    m = re.match(r"C '(.*)' (\d+)\s*$", ln.rstrip("\n"))
    if not m:
        continue
    key, cnt = m.group(1), int(m.group(2))
    fm = re.search(r"\x01f\x02([^\x01]*)", key)
    fname = fm.group(1) if fm else ""
    hit = [f for f in files if fname.endswith(f)]
    if not hit:
        continue
    page = re.search(r"page\x02v_(\w+)/", key)
    rows.append((hit[0], page.group(1) if page else "?", key, cnt))

for f in files:
    tot = collections.Counter(); hit = collections.Counter()
    for fn, k, key, c in rows:
        if fn != f: continue
        tot[k] += 1; hit[k] += (c > 0)
    print(f"{f}:")
    for k in sorted(tot):
        print(f"   {k:8s} {hit[k]}/{tot[k]} ({100 * hit[k] / tot[k]:.1f}%)")
miss = [(fn, k, key) for fn, k, key, c in rows if c == 0]
print(f"MISS={len(miss)}")
for fn, k, key in miss[:20]:
    print("  ", fn, k, key.replace("\x01", " | ").replace("\x02", "=")[:140])
