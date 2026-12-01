import json, subprocess, sys, collections

TOKEN = sys.argv[1]
cmd = ["curl", "-s", "--max-time", "20",
       "https://api.superdir.cn/member/digital_person/voice_cloning/preview/list",
       "-H", "token: " + TOKEN, "-H", "version: 1.8.1.1"]
data = json.loads(subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8").stdout)
items = data["data"]["items"]

by_model = collections.defaultdict(list)
for it in items:
    by_model[it["model_type"]].append(it)

MODEL_NAME = {2: "模型一", 3: "模型二(推荐)", 9: "模型三"}
print(f"共 {len(items)} 个语种条目，分 {len(by_model)} 个模型\n")
for mt in sorted(by_model):
    print(f"== model_type={mt}  {MODEL_NAME.get(mt,'?')}  ({len(by_model[mt])} 个语种)")
    for it in by_model[mt]:
        print(f"   voice_model={it['id']:<4} code={it['code']:<8} {it['language']}")
    print()

# 存 json 备查
out = {str(mt): [{"voice_model": i["id"], "code": i["code"], "language": i["language"]} for i in v]
       for mt, v in by_model.items()}
open("voice_models.json", "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
print("已保存 voice_models.json")
