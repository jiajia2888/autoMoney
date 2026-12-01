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

candidates = [
    "audio", "audio_path", "audio_oid", "audio_file", "audio_src", "audio_content",
    "voice", "voice_url", "voice_path", "tts_audio", "tts_url", "sound_url",
    "media_url", "url", "path", "audio_object", "audio_object_oid", "audio_name",
]

for k in candidates:
    r = call({k: "https://example.com/a.mp3"})
    msg = str(r.get("message"))
    hit = "音频地址不能为空" not in msg
    print(f"{'HIT ' if hit else '    '} {k:20s} code={r.get('code')} {msg[:110]}")
    if hit:
        print("     >>> 命中字段:", k)
        break
