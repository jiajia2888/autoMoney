import re, sys
path = "web/CjSqgLSAKu1b.js"
s = open(path, encoding="utf-8", errors="replace").read()

def ctx(keyword, before=400, after=800, limit=6):
    print(f"\n########## {keyword} ##########")
    n = 0
    for m in re.finditer(re.escape(keyword), s):
        a = max(0, m.start() - before)
        b = min(len(s), m.end() + after)
        print("---- pos", m.start())
        print(s[a:b])
        n += 1
        if n >= limit:
            break

ctx("axios.create", 200, 600, 8)
