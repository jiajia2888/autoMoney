import json, subprocess, sys

TOKEN = sys.argv[1]
BASE = "https://api.superdir.cn"

def call(path, method="POST", body=None):
    cmd = ["curl", "-s", "--max-time", "20", "-X", method, BASE + path,
           "-H", "Content-Type: application/json",
           "-H", "version: 1.8.1.1",
           "-H", "token: " + TOKEN,
           "-d", json.dumps(body if body is not None else {})]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    try:
        return json.loads(out)
    except Exception:
        return {"_raw": out[:200]}

# 故意传空对象，用后端校验错误反推必填字段
targets = [
    ("合成视频(核心)", "/member/digital_person/video/compose"),
    ("上传口播音频", "/member/digital_person/video/upload_audio"),
    ("重试合成", "/member/digital_person/video/retry_compose"),
    ("创建高质形象", "/member/digital_person/model/create"),
    ("创建极速形象", "/member/digital_person/model/create_fast"),
    ("创建照片形象", "/member/digital_person/model/create_photo"),
    ("创建分组", "/member/digital_person/group/create"),
    ("分组设置音色", "/member/digital_person/group/set_tts"),
    ("克隆音色", "/member/digital_person/voice_cloning/create"),
    ("删除形象", "/member/digital_person/model/delete"),
    ("批量保存", "/member/digital_person/video/batch_save"),
    ("批量删除", "/member/digital_person/video/batch_delete"),
    ("形象重命名", "/member/digital_person/model/rename"),
    ("移动到分组", "/member/digital_person/model/update_group"),
]

for name, path in targets:
    r = call(path)
    print(f"{name:16s} POST {path:50s} -> code={r.get('code')} msg={str(r.get('message'))[:100]}")
