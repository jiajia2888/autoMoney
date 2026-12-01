import json, subprocess, sys, urllib.parse

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"

def call(path, params=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    cmd = ["curl", "-s", "--max-time", "20", url,
           "-H", "Content-Type: application/json",
           "-H", "version: 1.8.1.1",
           "-H", "token: " + TOKEN]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:200]}

def brief(r, limit=400):
    return json.dumps(r, ensure_ascii=False)[:limit]

print("--- group/list 无参 ---")
print(brief(call("/member/digital_person/group/list")))

print("\n--- group/list_count ---")
print(brief(call("/member/digital_person/group/list_count")))

print("\n--- group/list?team_id=12059676 ---")
print(brief(call("/member/digital_person/group/list", {"team_id": 12059676})))

print("\n--- 团队列表 ---")
for p in ["/member/team/list", "/member/team/info", "/member/xt_user/info"]:
    r = call(p)
    print(p, "->", brief(r, 300))
