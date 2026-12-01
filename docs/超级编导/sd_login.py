# -*- coding: utf-8 -*-
"""
超级编导 · 登录工具

三种用法：

1. 直接复用客户端已登录的 token（最省事，通常不需要登录）
       python sd_login.py reuse

2. 账号密码登录
       python sd_login.py pwd <账号> <密码>

3. 手机验证码登录（两步）
       python sd_login.py sendcode <手机号>
       python sd_login.py mobile <手机号> <验证码>

登录成功后 token 会打印出来，并保存到同目录 token.txt，
sd_client.py 会自动优先使用 token.txt。
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.superdir.cn"
VERSION = "1.8.1.1"
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(HERE, "token.txt")
LSDB = os.path.expandvars(
    r"%APPDATA%\超级编导\Partitions\view\Local Storage\leveldb\000003.log"
)


def http(path, body=None, token=None, method="POST"):
    url = BASE + path
    data = json.dumps(body or {}).encode()
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("version", VERSION)
    if token:
        req.add_header("token", token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return {"_http": e.code, "_body": e.read()[:200].decode("utf-8", "replace")}


def token_from_client():
    """从 Electron 客户端 localStorage 里读当前登录 token"""
    if not os.path.exists(LSDB):
        return None
    data = open(LSDB, "rb").read()
    i = data.find(b"configToken")
    if i < 0:
        return None
    i += len("configToken") + 3
    tok = ""
    for b in data[i:i + 2048]:
        if 32 <= b < 127:
            tok += chr(b)
        else:
            break
    return tok or None


def decode(token):
    try:
        p = token.split(".")[1]
        p += "=" * (-len(p) % 4)
        return json.loads(base64.urlsafe_b64decode(p))
    except Exception:
        return {}


def save(token):
    open(TOKEN_FILE, "w", encoding="utf-8").write(token)
    payload = decode(token)
    print("\n登录成功")
    print(f"  uid      : {payload.get('uid')}")
    print(f"  biz_id   : {payload.get('biz_id')}")
    print(f"  identity : {payload.get('identity')}")
    print(f"  token    : {token[:24]}...{token[-8:]}")
    print(f"  已保存到 : {TOKEN_FILE}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd = sys.argv[1]

    if cmd == "reuse":
        t = token_from_client()
        if not t:
            print("客户端里没有登录态，请先在超级编导里登录，或用 pwd / mobile 方式登录。")
            return
        save(t)

    elif cmd == "pwd":
        if len(sys.argv) < 4:
            print("用法: python sd_login.py pwd <账号> <密码>")
            return
        r = http("/member/xt_user/password/login",
                 {"username": sys.argv[2], "password": sys.argv[3]})
        print("响应:", json.dumps(r, ensure_ascii=False)[:250])
        if r.get("code") == 0 and (r.get("data") or {}).get("token"):
            save(r["data"]["token"])

    elif cmd == "sendcode":
        if len(sys.argv) < 3:
            print("用法: python sd_login.py sendcode <手机号>")
            return
        r = http("/member/xt_user/phone/vcode", {"phone": sys.argv[2]})
        print("响应:", json.dumps(r, ensure_ascii=False)[:250])

    elif cmd == "mobile":
        if len(sys.argv) < 4:
            print("用法: python sd_login.py mobile <手机号> <验证码>")
            return
        r = http("/member/xt_user/mobile/login",
                 {"phone": sys.argv[2], "vcode": sys.argv[3]})
        print("响应:", json.dumps(r, ensure_ascii=False)[:250])
        if r.get("code") == 0 and (r.get("data") or {}).get("token"):
            save(r["data"]["token"])

    else:
        print(__doc__)


if __name__ == "__main__":
    main()
