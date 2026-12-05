"""Render one durable autoMoney fixed-IP video job (Windows host).

CosyVoice runs in the existing WSL environment. ComfyUI queues EchoMimic.
VedioProject's local composer is imported read-only, with bytecode disabled.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import requests
from PIL import Image, ImageDraw, ImageFont
from local_ip_animation import plan_story, render_animation, validate_plan, split_text
from local_ip_presenter import render_stable

sys.dont_write_bytecode = True
API='http://127.0.0.1:8188'
WIDTH,HEIGHT=720,1280


def wsl_path(path):
    path=Path(path).resolve().as_posix()
    if len(path)<3 or path[1:3]!=':/':raise ValueError('模型输入需位于本机磁盘')
    return '/mnt/'+path[0].lower()+path[2:]


def run(cmd, **kwargs):
    result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,**kwargs)
    if result.returncode:
        output=result.stdout.decode('utf-8',errors='replace') if isinstance(result.stdout,bytes) else result.stdout
        raise RuntimeError((output or '子任务执行失败')[-1800:])
    return result


def probe(path):
    r=run(['ffprobe','-v','error','-show_entries','format=duration:stream=width,height,codec_type','-of','json',str(path)])
    return json.loads(r.stdout)


def render(job, folder, progress):
    profile=job['profile'];voice=profile['voice']
    animation=job['style']=='animation'
    story=None
    if animation:
        progress('正在按文案语义设计动画分镜',2)
        if job.get('animation_plan'):
            supplied=job['animation_plan']
            parts=split_text(job['text'])
            validate_plan(supplied,len(parts))
            for scene,text in zip(supplied['scenes'],parts):scene['text']=text
            supplied.update(source_text=job['text'],planner='agent_authored_storyboard_v1',schema_version=1)
            (folder/'storyboard.json').write_text(json.dumps(supplied,ensure_ascii=False,indent=2),encoding='utf-8')
        story=plan_story(job['text'],folder,job.get('planner') or 'local')
    # Copy all inputs into this attempt's folder; never modify source material.
    for key,name in [('reference','reference.wav'),('portrait','portrait.png')]:
        shutil.copy2(profile[key],folder/name)
    session=requests.Session();session.trust_env=False
    progress('等待本机生成器空闲',3)
    deadline=time.monotonic()+2*3600
    while True:
        r=session.get(API+'/queue',timeout=15);r.raise_for_status();queue=r.json()
        if not queue.get('queue_running') and not queue.get('queue_pending'):break
        if time.monotonic()>deadline:raise TimeoutError('等待本机生成器超时')
        time.sleep(5)
    progress('正在生成固定IP配音',10)
    speech_config={**voice,'text':job['text'],'reference':wsl_path(folder/'reference.wav'),'output':wsl_path(folder/'speech.wav')}
    if story:speech_config['segments']=[s['text'] for s in story['scenes']]
    config=folder/'speech-config.json';config.write_text(json.dumps(speech_config,ensure_ascii=False),encoding='utf-8')
    wrapper=Path(__file__).parent/'local_ip_speech.sh'
    if not (folder/'speech.wav').exists() or (animation and not (folder/'speech-segments.json').exists()):
        run(['wsl','-d','Ubuntu-22.04','--','bash',wsl_path(wrapper),wsl_path(config)],timeout=1800)
    total=float(probe(folder/'speech.wav')['format']['duration'])
    if total<=0 or total>600:raise ValueError('本次配音需为0至600秒，请缩短文案后重试')
    if job['style']=='voice_test':
        progress('试听声音生成完成',100)
        return
    presenter=None
    look=profile.get('presenter') or {}
    if job['style']!='voiceover' and look.get('stability')=='reanchor8':
        presenter=render_stable(folder,look,total,run,wsl_path,progress)
    elif job['style']!='voiceover':
        progress('正在提交人物口播',30)
        for filename in ['portrait.png','speech.wav']:
            with (folder/filename).open('rb') as f:
                r=session.post(API+'/upload/image',files={'image':(job['id']+'-'+filename,f)},data={'type':'input','overwrite':'false'},timeout=120)
            r.raise_for_status();data=r.json()
            if filename=='portrait.png':portrait=data['name']
            else:audio=data['name']
        look=profile.get('presenter') or {}
        graph={
            '1':{'class_type':'LoadImage','inputs':{'image':portrait}},
            '2':{'class_type':'LoadAudio','inputs':{'audio':audio}},
            '3':{'class_type':'LocalEchoMimic','inputs':{'image':['1',0],'audio':['2',0],'prompt':look.get('prompt') or 'A woman speaking naturally to the camera, subtle lip movements, minimal head movement, steady camera and background.','steps':look.get('steps') or 5,'seed':look.get('seed',43)}},
            '4':{'class_type':'SaveVideo','inputs':{'video':['3',0],'filename_prefix':'ip-batch/'+job['id'],'format':'mp4','format.codec':'auto'}}}
        # Resume a known prompt instead of duplicating an expensive GPU job.
        receipt=folder/'comfy-job.json'
        if receipt.exists():
            prompt=json.loads(receipt.read_text(encoding='utf-8'))['prompt_id']
        else:
            r=session.post(API+'/prompt',json={'prompt':graph},timeout=30);r.raise_for_status()
            prompt=r.json()['prompt_id'];receipt.write_text(json.dumps({'prompt_id':prompt,'graph':graph}),encoding='utf-8')
        progress('人物口播排队或生成中',40)
        deadline=time.monotonic()+2*3600
        while True:
            r=session.get(API+'/history/'+prompt,timeout=20);r.raise_for_status();record=r.json().get(prompt)
            if record:
                status=record.get('status',{})
                if status.get('status_str')=='error':
                    receipt.unlink(missing_ok=True)
                    raise RuntimeError('人物口播生成失败，请查看ComfyUI任务 '+prompt)
                if status.get('completed'):
                    outputs=record.get('outputs',{}).get('4',{})
                    media=next((v for values in outputs.values() if isinstance(values,list) for v in values if isinstance(v,dict) and str(v.get('filename','')).endswith('.mp4')),None)
                    if not media:raise RuntimeError('人物口播任务完成但没有视频文件')
                    r=session.get(API+'/view',params={k:media[k] for k in ['filename','subfolder','type'] if k in media},timeout=180)
                    r.raise_for_status();presenter=folder/'presenter.mp4';presenter.write_bytes(r.content);break
            if time.monotonic()>deadline:raise TimeoutError('人物口播仍未完成；重试前请检查ComfyUI中的原任务 '+prompt)
            time.sleep(5)
    if animation:
        progress('正在渲染语义动画与同步字幕',75)
        render_animation(job,folder,total,run)
        output=folder/'final.part.mp4'
        # Square portrait window, inset from both edges and below subtitles.
        run(['ffmpeg','-y','-v','error','-i',str(folder/'background.mp4'),'-i',str(presenter),'-i',str(folder/'speech.wav'),'-filter_complex','[1:v]scale=184:184:force_original_aspect_ratio=increase,crop=184:184,setsar=1,fps=30,drawbox=x=0:y=0:w=iw:h=ih:color=0xb9f66b:t=3[p];[0:v][p]overlay=x=W-w-42:y=H-h-66:shortest=1[v]','-map','[v]','-map','2:a:0','-t',str(total),'-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-af','loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000','-c:a','aac','-b:a','192k','-movflags','+faststart',str(output)],timeout=900)
        finish_output(output,folder,total,run)
        (folder/'result.json').write_text(json.dumps({'duration':total,'mode':'semantic_animation','planner':story['planner'],'scene_count':len(story['scenes']),'presenter':{'position':'bottom-right','shape':'square','width':184,'height':184},'voice_settings':voice,'subtitle_mode':'segment_audio_aligned_with_estimated_phrase_times'},ensure_ascii=False,indent=2),encoding='utf-8')
        progress('生成完成',100)
        return
    progress('正在剪辑商品镜头',75)
    sources=job['materials'];clips=[];remaining=total;index=0
    # Original-speed cuts preserve natural food motion; cycle the selected
    # product's angles when a voiceover is longer than the available footage.
    while remaining>0.02:
        source=sources[(index+job['index']-1)%len(sources)]
        available=float(probe(source)['format']['duration'])
        segment=min(3.5,max(0,available-0.1),remaining)
        if segment<0.1:raise ValueError('商品镜头过短')
        path=folder/f'cut-{index:03d}.mp4'
        run(['ffmpeg','-y','-v','error','-i',source,'-an','-vf',f'scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},setsar=1,fps=30','-t',str(segment),'-c:v','libx264','-preset','fast','-crf','20',str(path)],timeout=180)
        clips.append(path);remaining-=segment;index+=1
    manifest=folder/'cuts.txt';manifest.write_text(''.join(f"file '{p.name}'\n" for p in clips),encoding='utf-8')
    bg=folder/'background.mp4'
    run(['ffmpeg','-y','-v','error','-f','concat','-safe','1','-i',str(manifest),'-t',str(total),'-c','copy',str(bg)],timeout=180)
    video=bg
    if presenter:
        progress('正在合成人物小窗',86)
        composer=Path('D:/VedioProject/scripts/template_talker.py')
        spec=importlib.util.spec_from_file_location('local_ip_talker',composer);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        scenes=[{'start':0,'end':total,'mode':'pip','position':'top-right','size_pct':32,'ring':'solid'}]
        if job['style']=='brief_pip' and total>3:scenes=[{**scenes[0],'end':3},{'start':3,'end':total,'mode':'bg'}]
        video=folder/'composed.mp4'
        module.compose_talker_template(presenter,[bg],video,folder/'compose-work',width=WIDTH,height=HEIGHT,pip_size_pct=32,border_px=3,scenes=scenes)
    overlay=Image.new('RGBA',(WIDTH,HEIGHT),(0,0,0,0));draw=ImageDraw.Draw(overlay)
    font=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc',32)
    # Keep titles out of the right-side presenter and wrap to fit the product.
    title=job['title'][:32];lines=[title[i:i+12] for i in range(0,len(title),12)]
    for i,line in enumerate(lines[:3]):draw.text((30,52+i*45),line,font=font,fill='white',stroke_width=2,stroke_fill='#4b2117')
    draw.text((WIDTH-24,HEIGHT-30),'AI辅助制作',anchor='rs',font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20),fill='white',stroke_width=1,stroke_fill='#4b2117')
    overlay.save(folder/'overlay.png')
    progress('正在导出并校验成片',94)
    output=folder/'final.part.mp4'
    run(['ffmpeg','-y','-v','error','-i',str(video),'-i',str(folder/'overlay.png'),'-i',str(folder/'speech.wav'),'-filter_complex','[0:v][1:v]overlay=0:0[v]','-map','[v]','-map','2:a:0','-t',str(total),'-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-af','loudnorm=I=-16:TP=-1.5:LRA=11','-c:a','aac','-b:a','192k','-movflags','+faststart',str(output)],timeout=600)
    finish_output(output,folder,total,run)
    (folder/'result.json').write_text(json.dumps({'duration':total,'food_background':'full_frame','presenter_box_area_fraction':0 if not presenter else 0.0605,'materials':sources,'voice_settings':voice,'subtitle_mode':'title_only'},ensure_ascii=False,indent=2),encoding='utf-8')
    progress('生成完成',100)


def finish_output(output,folder,total,run):
    info=probe(output)
    if abs(float(info['format']['duration'])-total)>0.15:raise RuntimeError('成片时长与配音不一致')
    types={s['codec_type'] for s in info['streams']}
    if not {'audio','video'}<=types:raise RuntimeError('成片缺少声音或画面')
    run(['ffmpeg','-v','error','-i',str(output),'-f','null','-'],timeout=300)
    output.replace(folder/'final.mp4')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--job',required=True);args=parser.parse_args()
    path=Path(args.job).resolve();job=json.loads(path.read_text(encoding='utf-8'));folder=path.parent
    def progress(message,percent):
        temp=folder/'progress.json.tmp';temp.write_text(json.dumps({'message':message,'percent':percent},ensure_ascii=False),encoding='utf-8');temp.replace(folder/'progress.json');print(message,flush=True)
    try:render(job,folder,progress)
    except Exception as e:
        progress(str(e)[-2000:],0);raise


if __name__=='__main__':main()
