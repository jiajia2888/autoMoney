import re, collections, sys, json, os

path = sys.argv[1] if len(sys.argv) > 1 else "web/CjSqgLSAKu1b.js"
s = open(path, encoding="utf-8", errors="replace").read()

BT = chr(96)
urls = re.findall(r"url:\s*" + BT + r"([^" + BT + r"]+)" + BT, s)
print("total url defs:", len(urls))

groups = collections.Counter()
for u in urls:
    p = [x for x in u.split("/") if x]
    groups["/".join(p[:2])] += 1
print("--- 按前缀分组 ---")
for k, v in sorted(groups.items(), key=lambda x: -x[1]):
    print(f"{v:5d}  {k}")

print("--- 含 figure / digital / voice / clone 的接口 ---")
for u in sorted(set(urls)):
    if re.search(r"figure|digital|voice|clone|avatar|human|tts|audio", u, re.I):
        print("  ", u)
