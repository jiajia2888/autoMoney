# -*- coding: utf-8 -*-
"""
超级编导 · 数字分身 API 简易客户端
自动从本机客户端 localStorage 读取登录 token，无需手动粘贴。

用法:
    python sd_client.py groups                 # 分组列表
    python sd_client.py models [group_id]      # 形象列表
    python sd_client.py page                   # 形象分页
    python sd_client.py videos                 # 已合成视频
    python sd_client.py voices                 # 我的克隆音色
    python sd_client.py tags                   # 形象标签
    python sd_client.py compose <model_id> <audio_url> <duration_ms>
"""
import json
import os
import sys
import urllib.request
import urllib.error
import urllib.parse

BASE = "https://api.superdir.cn"
VERSION = "1.8.1.1"

LSDB = os.path.expandvars(
    r"%APPDATA%\超级编导\Partitions\view\Local Storage\leveldb\000003.log"
)


def get_token():
    """优先用 sd_login.py 保存的 token.txt，否则从客户端 localStorage 里取"""
    token_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "token.txt")
    if os.path.exists(token_file):
        t = open(token_file, encoding="utf-8").read().strip()
        if t:
            return t
    if not os.path.exists(LSDB):
        raise SystemExit(f"找不到登录态文件: {LSDB}\n请先启动超级编导并登录。")
    data = open(LSDB, "rb").read()
    i = data.find(b"configToken")
    if i < 0:
        raise SystemExit("未找到 configToken，请在客户端里重新登录一次。")
    i += len("configToken") + 3
    tok = ""
    for b in data[i:i + 2048]:
        if 32 <= b < 127:
            tok += chr(b)
        else:
            break
    return tok


TOKEN = get_token()


def request(path, method="GET", params=None, body=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    payload = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=payload, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("version", VERSION)
    req.add_header("token", TOKEN)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return {"_http_error": e.code, "_body": e.read()[:300].decode("utf-8", "replace")}


def ok(res):
    if res.get("code") == 0:
        return True
    print(f"  ! code={res.get('code')} message={res.get('message')}")
    return False


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]

    if cmd == "groups":
        res = request("/member/digital_person/group/list")
        if ok(res):
            for g in res["data"]["items"]:
                print(f"  [{g['id']}] {g['name']}")

    elif cmd == "models":
        gid = int(sys.argv[2]) if len(sys.argv) > 2 else None
        if gid:
            res = request("/member/digital_person/model/list", "GET", {"group_id": gid})
        else:
            res = request("/member/digital_person/model/page", "GET",
                          {"page": 1, "page_size": 50})
        if ok(res):
            for m in res["data"]["items"]:
                print(f"  [{m['id']}] {m['name']}  group={m.get('group_id')} "
                      f"status={m.get('status')} audit={m.get('audit_status')} "
                      f"{m.get('width')}x{m.get('height')}")

    elif cmd == "page":
        res = request("/member/digital_person/model/page", "GET",
                      {"page": 1, "page_size": 20})
        if ok(res):
            print(json.dumps(res["data"], ensure_ascii=False, indent=2)[:3000])

    elif cmd == "videos":
        res = request("/member/digital_person/video/list", "GET",
                      {"page": 1, "page_size": 20})
        if ok(res):
            print(f"  共 {res['data'].get('total')} 条")
            for v in res["data"].get("items", []):
                print(f"  [{v.get('id')}] {v.get('name')} status={v.get('status')}")

    elif cmd == "voices":
        res = request("/member/digital_person/voice_cloning/list", "GET",
                      {"page": 1, "page_size": 20})
        if ok(res):
            print(f"  共 {res['data'].get('total')} 条")
            for v in res["data"].get("items", []):
                print(f"  [{v.get('id')}] {v.get('name')}")

    elif cmd == "tags":
        res = request("/member/digital_person/model/find_tags")
        if ok(res):
            print("  " + " / ".join(t["name"] for t in res["data"]["items"]))

    elif cmd == "overview":
        # 还原数字分身首页：分组 + 公共库 + 我的形象
        print("== 我的分组 ==")
        res = request("/member/digital_person/group/list_count", "GET", {"type": 1})
        if ok(res):
            for g in res["data"]["items"]:
                print(f"  [{g['id']:>7}] {g['name']:<20s} 形象数={g.get('model_count')}")
        print("\n== 公共数字分身 ==")
        res = request("/member/digital_person/model/template/list", "GET",
                      {"page": 1, "page_size": 10})
        if ok(res):
            d = res["data"]
            print(f"  共 {d.get('total')} 个公共形象，前 10 个：")
            for m in d.get("items", [])[:10]:
                print(f"  [{m['id']:>7}] {m.get('name')}")
        print("\n== 我的形象 ==")
        res = request("/member/digital_person/model/page", "GET",
                      {"page": 1, "page_size": 50})
        if ok(res):
            d = res["data"]
            print(f"  共 {d.get('total')} 个")
            for m in d.get("items", []):
                print(f"  [{m['id']:>7}] {m.get('name'):<12s} "
                      f"group={m.get('group_id')} {m.get('width')}x{m.get('height')}")

    elif cmd == "compose":
        if len(sys.argv) < 5:
            print("用法: compose <model_id> <audio_url> <duration_ms>")
            return
        body = {
            "model_id": int(sys.argv[2]),
            "url": sys.argv[3],
            "duration": int(sys.argv[4]),
        }
        res = request("/member/digital_person/video/compose", "POST", body=body)
        print(json.dumps(res, ensure_ascii=False, indent=2)[:1500])

    else:
        print(__doc__)


if __name__ == "__main__":
    main()
