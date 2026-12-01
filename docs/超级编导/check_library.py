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

def show(name, r, n=6):
    print(f"\n--- {name} --- code={r.get('code')} msg={str(r.get('message'))[:60]}")
    d = r.get("data")
    if not isinstance(d, dict):
        print("   ", str(r)[:200]); return
    items = d.get("items") or d.get("list") or []
    print(f"    total={d.get('total')} items={len(items)}")
    for it in items[:n]:
        if isinstance(it, dict):
            print(f"    [{it.get('id')}] {it.get('name')} group={it.get('group_id')} is_sys={it.get('is_sys')}")

# 公共/模板形象库
show("model/template/list", call("/member/digital_person/model/template/list"))
show("model/montage/list", call("/member/digital_person/model/montage/list"))
show("model/montage/template/list", call("/member/digital_person/model/montage/template/list"))
show("model/page 无参", call("/member/digital_person/model/page", {"page": 1, "page_size": 10}))
show("model/page group_id=0", call("/member/digital_person/model/page", {"page": 1, "page_size": 10, "group_id": 0}))
show("group/list_count type=1", call("/member/digital_person/group/list_count", {"type": 1}))
