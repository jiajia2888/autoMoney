import re
s = open("web/CjSqgLSAKu1b.js", encoding="utf-8", errors="replace").read()

# 找这些 api 函数在业务代码里的调用点
for fn in ["Zrn", "Irn", "Xrn", "krn", "rin", "iin", "Urn"]:
    print(f"\n{'#'*30} {fn} {'#'*30}")
    n = 0
    for m in re.finditer(r"[^\w$]" + fn + r"\(", s):
        a = max(0, m.start() - 500)
        b = min(len(s), m.end() + 500)
        seg = s[a:b]
        # 跳过定义处
        if "url:`" in seg and m.start() < 300000:
            continue
        print("---- pos", m.start())
        print(seg)
        n += 1
        if n >= 2:
            break
