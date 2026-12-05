import json, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
source=ROOT/'.local/local-ai/video-queue/7ac7d1d80e58f4f8015af3ebf76252c9'
out=ROOT/'.local/local-ai/output/ip-revision-30s';out.mkdir(parents=True,exist_ok=True)
def wsl(p):return '/mnt/d/'+p.relative_to(Path('D:/')).as_posix()
c=json.loads((source/'speech-config.json').read_text(encoding='utf-8'))
c.update(speed=1.12,segments=c['segments'][:7],output=wsl(out/'speech-full.wav'),mode='instruct2')
c['instructions']=[
 '请用略快的语速，自然地反问。',
 '请用略快的语速，略带感慨地说。',
 '请用略快的语速，自然地表达疑问。',
 '请用略快的语速，自信亲切地说。',
 '请用略快的语速，认真强调重点。',
 '请用略快的语速，自然地讲解。',
 '请用略快的语速，自信自然地说。']
(out/'speech-config.json').write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(source/'portrait.png',out/'portrait.png')
story=json.loads((source/'storyboard.json').read_text(encoding='utf-8'));story['scenes']=story['scenes'][:7]
(out/'storyboard.json').write_text(json.dumps(story,ensure_ascii=False,indent=2),encoding='utf-8')
args=json.loads((ROOT/'.local/local-ai/output/ip-reanchor-30s/input.json').read_text())
args.update(image=wsl(out/'portrait.png'),audio=wsl(out/'speech.wav'),output_dir=wsl(out))
(out/'input.json').write_text(json.dumps(args,indent=2),encoding='utf-8')
print(out)
