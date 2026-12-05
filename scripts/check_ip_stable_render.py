"""Exercise the production renderer with approved cached model outputs.

Runs real animation/color/composition/decoding. Does not submit fresh inference.
"""
import json,shutil
from pathlib import Path
from local_ip_render import render
ROOT=Path(__file__).resolve().parent.parent
source=ROOT/'.local/local-ai/output/ip-revision-30s'
original=ROOT/'.local/local-ai/video-queue/7ac7d1d80e58f4f8015af3ebf76252c9'
out=ROOT/'.local/checks/ip-stable-production-render';out.mkdir(exist_ok=True)
job=json.loads((original/'job.json').read_text(encoding='utf-8'))
story=json.loads((source/'storyboard.json').read_text(encoding='utf-8'))
job['animation_plan']=story;job['text']='\n'.join(s['text'] for s in story['scenes'])
job['profile']['voice'].update(mode='instruct2',speed=1.12)
job['profile']['presenter']['stability']='reanchor8'
for name in ['speech.wav','speech-segments.json']:shutil.copy2(source/name,out/name)
work=out/'presenter-work';work.mkdir(exist_ok=True)
for name in ['presenter.mp4','media.json']:shutil.copy2(source/name,work/name)
render(job,out,lambda message,percent:print(percent,message,flush=True))
assert (out/'final.mp4').is_file()
settings=json.loads((out/'presenter-settings.json').read_text())
assert settings['reset_times']==[0,8,16,24]
print('PASS production renderer with cached approved model outputs; real animation/color/composition/full decode')
