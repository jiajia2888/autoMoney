import re, sys, glob

BT = chr(96)
files = sys.argv[1:] or ["web/CjSqgLSAKu1b.js"]
for f in files:
    s = open(f, encoding="utf-8", errors="replace").read()
    urls = re.findall(r"url:\s*" + BT + r"([^" + BT + r"]+)" + BT, s)
    hit = sorted({u for u in urls if re.search(r"oss|upload|material|resource|voice|audio", u, re.I)})
    if hit:
        print(f"### {f} ({len(urls)} urls)")
        for u in hit:
            print("  ", u)
