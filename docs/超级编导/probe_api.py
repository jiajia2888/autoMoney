import json, subprocess, sys, urllib.parse

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"

def call(path, method="GET", params=None, body=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    cmd = ["curl", "-s", "--max-time", "20", "-X", method, url,
           "-H", "Content-Type: application/json",
           "-H", "version: 1.8.1.1",
           "-H", "token: " + TOKEN]
    if body:
        cmd += ["-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:300]}

def shape(obj, depth=0, maxd=3):
    """只输出结构，不输出具体业务值"""
    if depth > maxd:
        return "..."
    if isinstance(obj, dict):
        return {k: shape(v, depth + 1, maxd) for k, v in obj.items()}
    if isinstance(obj, list):
        if not obj:
            return []
        return [shape(obj[0], depth + 1, maxd)] + ([f"...共{len(obj)}条"] if len(obj) > 1 else [])
    if isinstance(obj, str):
        return "str" if len(obj) > 40 else obj
    return obj

tests = [
    ("数字人分组列表", "/member/digital_person/group/list", "GET", {"page": 1, "page_size": 20}, None),
    ("数字人形象分页", "/member/digital_person/model/page", "GET", {"page": 1, "page_size": 5}, None),
    ("数字人形象列表", "/member/digital_person/model/list", "GET", {"group_id": 169270}, None),
    ("分身视频列表", "/member/digital_person/video/list", "GET", {"page": 1, "page_size": 5}, None),
    ("克隆音色列表", "/member/digital_person/voice_cloning/list", "GET", {"page": 1, "page_size": 5}, None),
    ("模板音色", "/member/digital_person/template/tts", "GET", None, None),
    ("形象标签", "/member/digital_person/model/find_tags", "GET", None, None),
]

for name, path, method, params, body in tests:
    r = call(path, method, params, body)
    print("\n" + "=" * 70)
    print(f"{name}  {method} {path}")
    print("原始 code:", r.get("code"), "| message:", str(r.get("message"))[:80])
    if "data" in r:
        print(json.dumps(shape(r["data"]), ensure_ascii=False, indent=1)[:1500])
    else:
        print(str(r)[:400])
