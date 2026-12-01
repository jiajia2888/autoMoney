import json, subprocess, sys

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"

def call(path, body):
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

def drill(path, seed, rounds=12):
    body = dict(seed)
    print(f"\n### {path}")
    for i in range(rounds):
        r = call(path, body)
        code, msg = r.get("code"), str(r.get("message"))
        print(f"  {i}: code={code} msg={msg[:160]}")
        if code == 0:
            print("  -> 通过")
            break
        # 从错误里解析缺失字段名
        miss = []
        for seg in msg.split(";"):
            seg = seg.strip()
            if seg.endswith("为必填字段"):
                miss.append(seg.replace("为必填字段", "").strip())
            elif seg.endswith("不能为空"):
                miss.append(seg.replace("不能为空", "").strip())
        guess_map = {
            "音频地址": "audio_url", "视频地址": "video_url", "形象id": "model_id",
            "形象": "model_id", "文本": "text", "标题": "title", "名称": "name",
        }
        added = False
        for m in miss:
            key = guess_map.get(m, m)
            if key not in body:
                body[key] = "https://example.com/a.mp3" if "url" in key or "地址" in m else 1
                print(f"     + {key}")
                added = True
        if not added:
            break
    print("  final body keys:", list(body.keys()))

drill("/member/digital_person/video/compose", {})
drill("/member/digital_person/video/batch_save", {})
