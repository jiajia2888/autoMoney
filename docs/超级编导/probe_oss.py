import json, subprocess, sys
import urllib.parse

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"

def post(path, body):
    cmd = ["curl", "-s", "--max-time", "20", "-X", "POST", BASE + path,
           "-H", "Content-Type: application/json",
           "-H", "version: 1.8.1.1",
           "-H", "token: " + TOKEN,
           "-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:200]}

print("=== OSS 上传接口必填 ===")
for p in ["/member/oss/object/upload", "/member/oss/object/upload/url",
          "/member/oss/object/multipart/init"]:
    r = post(p, {})
    print(f"  {p:42s} code={r.get('code')} {str(r.get('message'))[:150]}")

print("\n=== voice_cloning/create 字段枚举 ===")
cands = ["material_code", "code", "file_code", "source_oid", "train_oid", "sample_oid",
         "audio_file_oid", "material_url", "sample_url", "train_url", "source_url",
         "voice_material", "material", "attachment", "attachments", "file_id",
         "file_path", "local_path", "oss_key", "object_key", "bucket_key"]
base = {"name": "probe_test"}
for k in cands:
    b = dict(base); b[k] = "abc123"
    r = post("/member/digital_person/voice_cloning/create", b)
    msg = str(r.get("message"))
    print(f"{'HIT ' if '找不到对应的素材信息' not in msg else '    '} {k:18s} code={r.get('code')} {msg[:90]}")
