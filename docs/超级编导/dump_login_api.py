import re, json

s = open("web/gRjPRi5YkGcL.js", encoding="utf-8", errors="replace").read()
BT = chr(96)

# 提取形如 xxxApi = e => http({url:`/path`,data:e,method:`post`})
pat = re.compile(
    r"([A-Za-z_$][\w$]*)\s*=\s*([A-Za-z_$][\w$]*)\s*=>\s*([A-Za-z_$][\w$]*)\(\{url:\s*"
    + BT + r"([^" + BT + r"]+)" + BT + r"([^}]{0,200})\}"
)
rows = {}
for m in pat.finditer(s):
    name, param, client, url, tail = m.groups()
    meth = "POST"
    mm = re.search(r"method:\s*[\"'`]([a-z]+)", tail)
    if mm:
        meth = mm.group(1).upper()
    rows[url] = (meth, name)

auth = {u: v for u, v in rows.items() if re.search(r"xt_user|weixin|login|oauth|third", u, re.I)}
print(f"=== 登录/账号相关接口 ({len(auth)}) ===")
for u in sorted(auth):
    meth, name = auth[u]
    print(f"{meth:5s} {u:50s} <- {name}")

# token 存储 key
print("\n=== configToken 写入点 ===")
for m in re.finditer(r".{200}setItem[^)]{0,40}configToken.{200}", s):
    print(m.group(0)[:450])

print("\n=== 登录成功后的处理 (局部) ===")
idx = s.find("/member/xt_user/password/login")
print(s[max(0, idx-600): idx+1500])
