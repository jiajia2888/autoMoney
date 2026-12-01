import json, subprocess, sys, urllib.parse

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"

def call(path, params=None, body=None, method="GET"):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    cmd = ["curl", "-s", "--max-time", "20", "-X", method, url,
           "-H", "Content-Type: application/json",
           "-H", "version: 1.8.1.1",
           "-H", "token: " + TOKEN]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:200]}

print("=== 1. group/list 带 type 参数 ===")
for t in [0, 1, 2, 3]:
    r = call("/member/digital_person/group/list", {"type": t})
    n = len(r.get("data", {}).get("items", [])) if isinstance(r.get("data"), dict) else "-"
    print(f"  type={t}: code={r.get('code')} items={n}")

print("\n=== 2. group/list_count 带 type ===")
for t in [0, 1, 2]:
    r = call("/member/digital_person/group/list_count", {"type": t})
    print(f"  type={t}: {json.dumps(r, ensure_ascii=False)[:220]}")

print("\n=== 3. 登录接口必填校验 ===")
for p in ["/member/xt_user/password/login", "/member/xt_user/mobile/login",
          "/member/xt_user/phone/vcode", "/member/weixin/ticket/create"]:
    r = call(p, body={}, method="POST")
    print(f"  {p} -> code={r.get('code')} msg={str(r.get('message'))[:110]}")
