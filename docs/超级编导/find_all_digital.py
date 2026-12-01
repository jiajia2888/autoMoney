import re

s = open("web/CjSqgLSAKu1b.js", encoding="utf-8", errors="replace").read()

print("=== 所有 fetch( 形式的硬编码接口 ===")
for m in re.finditer(r"fetch\(\s*`\$\{[A-Za-z_$]+\}([^`]+)`", s):
    print("  ", m.group(1))

print("\n=== 所有含 digital_person 的字符串 ===")
for u in sorted(set(re.findall(r"/(?:member|api|digital)/[A-Za-z0-9_/\-]*digital[A-Za-z0-9_/\-]*", s))):
    print("  ", u)
for u in sorted(set(re.findall(r"/member/digital_person/[A-Za-z0-9_/\-]+", s))):
    print("  ", u)
