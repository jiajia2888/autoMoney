import re, sys

path = sys.argv[1] if len(sys.argv) > 1 else "web/CjSqgLSAKu1b.js"
s = open(path, encoding="utf-8", errors="replace").read()
BT = chr(96)

# 匹配形如 const xxx = e => cL({url:`...`, data:e, method:"POST"})
pat = re.compile(
    r"([A-Za-z_$][\w$]*)\s*=\s*\(?\s*([A-Za-z_$\w{},\s\[\]]*?)\s*\)?\s*=>\s*"
    r"([A-Za-z_$][\w$]*\(\{[^}]{0,300}?url:\s*" + BT + r"([^" + BT + r"]+)" + BT + r"[^}]{0,300}?\})\)"
)

results = []
for m in pat.finditer(s):
    name, params, body, url = m.group(1), m.group(2), m.group(3), m.group(4)
    ment = "POST"
    mm = re.search(r"method:\s*[\"'`]([A-Za-z]+)", body)
    if mm:
        ment = mm.group(1).upper()
    results.append((url, ment, name, body[:200]))

# 也扫非箭头函数形式
pat2 = re.compile(
    r"([A-Za-z_$][\w$]*)\s*\(([^)]*)\)\s*\{[^}]{0,200}?url:\s*" + BT + r"([^" + BT + r"]+)" + BT
)

def show(items, title):
    print(f"\n===== {title} ({len(items)}) =====")
    for url, meth, name, body in items:
        print(f"{meth:5s} {url:45s} <- {name}")

sel = [r for r in results if re.search(r"digital_person|digital/|figure", r[0], re.I)]
sel.sort(key=lambda x: x[0])
show(sel, "数字分身相关接口")

print("\n\n===== 完整定义(含参数体) =====")
for url, meth, name, body in sel:
    print(f"\n[{meth}] {url}\n   fn: {name}\n   {body}")
