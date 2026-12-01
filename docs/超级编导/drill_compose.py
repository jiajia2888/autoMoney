import json, subprocess, sys

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"

def call(path, body):
    cmd = ["curl", "-s", "--max-time", "15", "-X", "POST", BASE + path,
           "-H", "Content-Type: application/json",
           "-H", "version: 1.8.1.1",
           "-H", "token: " + TOKEN,
           "-d", json.dumps(body)]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:150]}

body = {"url": "https://example.com/a.mp3", "duration": 5000}
seen = set()
print("### /member/digital_person/video/compose 逐层探测")
for i in range(14):
    r = call("/member/digital_person/video/compose", body)
    code, msg = r.get("code"), str(r.get("message"))
    print(f"{i}: code={code} msg={msg[:150]}")
    print("   body:", json.dumps(body, ensure_ascii=False))
    if code == 0:
        break
    if msg in seen:
        break
    seen.add(msg)
    # 逐个补常见字段
    for cand, val in [
        ("duration", 5000), ("model_id", 349876), ("figure_id", 349876),
        ("digital_id", 349876), ("name", "test"), ("title", "test"),
        ("width", 1080), ("height", 1920), ("bg_url", ""),
        ("scene_type", 1), ("speed", 1), ("volume", 100),
    ]:
        if "时长" in msg and cand == "duration" and "duration" not in body:
            body["duration"] = val
            break
        if ("形象" in msg or "数字人" in msg) and cand == "model_id" and "model_id" not in body:
            body["model_id"] = val
            break
        if "名称" in msg and cand == "name" and "name" not in body:
            body["name"] = val
            break
    else:
        print("   无法自动推断，停止")
        break

print("\n### 同样探测 upload_audio 的 form 字段")
cmd = ["curl", "-s", "--max-time", "15", "-X", "POST",
       BASE + "/member/digital_person/video/upload_audio",
       "-H", "token: " + TOKEN, "-F", "file=@/dev/null"]
out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
print(out[:300])
