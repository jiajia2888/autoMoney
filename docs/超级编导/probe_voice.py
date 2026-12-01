import json, subprocess, sys

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"

def call(path, body=None, method="POST", params=None):
    import urllib.parse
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

print("=== voice_cloning 各接口必填校验 ===")
for p in ["/member/digital_person/voice_cloning/create",
          "/member/digital_person/voice_cloning/list",
          "/member/digital_person/voice_cloning/get",
          "/member/digital_person/voice_cloning/preview/list",
          "/member/digital_person/voice_cloning/fav_list",
          "/member/digital_person/voice_cloning/download_points"]:
    r = call(p, body={})
    print(f"  {p:55s} code={r.get('code')} msg={str(r.get('message'))[:120]}")

print("\n=== 逐步补字段 ===")
base = {}
for k, v in [("name", "test_voice")]:
    base[k] = v
r = call("/member/digital_person/voice_cloning/create", body=base)
print("  仅 name ->", r.get("code"), str(r.get("message"))[:150])

for cand in ["url", "audio_url", "object_oid", "oid", "file_url", "voice_url", "path", "video_url"]:
    b = dict(base); b[cand] = "https://example.com/a.mp3"
    r = call("/member/digital_person/voice_cloning/create", body=b)
    msg = str(r.get("message"))
    print(f"  +{cand:14s} -> code={r.get('code')} {msg[:110]}")
