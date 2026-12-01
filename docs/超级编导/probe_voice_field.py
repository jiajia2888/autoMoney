import json, subprocess, sys

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"
PATH = "/member/digital_person/voice_cloning/create"

def call(body):
    cmd = ["curl", "-s", "--max-time", "20", "-X", "POST", BASE + PATH,
           "-H", "Content-Type: application/json",
           "-H", "version: 1.8.1.1",
           "-H", "token: " + TOKEN,
           "-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:200]}

base = {"name": "probe_test"}
r = call(base)
print("基线:", r.get("code"), str(r.get("message"))[:100])

cands = [
    "object_oid", "oid", "audio_oid", "file_oid", "material_id", "resource_id",
    "url", "audio_url", "file_url", "path", "audio", "file", "voice_url",
    "audio_path", "material_oid", "oss_oid", "object_id", "key", "fid", "id",
]
for k in cands:
    b = dict(base); b[k] = "abc123"
    r = call(b)
    msg = str(r.get("message"))
    changed = "找不到对应的素材信息" not in msg
    print(f"{'HIT ' if changed else '    '} {k:16s} code={r.get('code')} {msg[:100]}")
