import json, subprocess, sys

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"
PATH = "/member/digital_person/video/compose"

def call(body):
    cmd = ["curl", "-s", "--max-time", "15", "-X", "POST", BASE + PATH,
           "-H", "Content-Type: application/json",
           "-H", "version: 1.8.1.1",
           "-H", "token: " + TOKEN,
           "-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:150]}

base = {"url": "https://example.com/a.mp3", "duration": 5000}
for k in ["model_id", "figure_id", "digital_id", "digital_model_id", "avatar_id", "d_id", "person_id", "id"]:
    b = dict(base); b[k] = 349876
    r = call(b)
    msg = str(r.get("message"))
    hit = "模型id不能为空" not in msg
    print(f"{'HIT ' if hit else '    '} {k:18s} code={r.get('code')} {msg[:120]}")
    if hit:
        base[k] = 349876
        cur = k
        break

print("\n--- 继续 ---")
for i in range(10):
    r = call(base)
    msg = str(r.get("message"))
    print(f"{i}: code={r.get('code')} msg={msg[:140]}  | body={list(base.keys())}")
    if r.get("code") == 0:
        break
    added = False
    for k, v in [("width", 1080), ("height", 1920), ("name", "test"), ("scene_type", 1), ("speed", 1)]:
        if k not in base and k.replace("_", " ") not in msg:
            continue
    # 手动映射
    if "时长" in msg and "duration" not in base:
        base["duration"] = 5000; added = True
    elif "名称" in msg and "name" not in base:
        base["name"] = "test"; added = True
    if not added:
        break
