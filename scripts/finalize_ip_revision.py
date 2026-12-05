"""Prepare synchronized animation or finalize the isolated second review clip."""
import json, subprocess, sys
from pathlib import Path
import cv2
import numpy as np
ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'.local/local-ai/output/ip-revision-30s'
SOURCE=ROOT/'.local/local-ai/video-queue/7ac7d1d80e58f4f8015af3ebf76252c9'
def run(args,**kwargs):subprocess.run(list(map(str,args)),check=True,**kwargs)
def ff(args):run(['ffmpeg','-y','-v','error',*args])
def prepare():
    from local_ip_animation import render_animation
    duration=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',str(OUT/'speech-full.wav')]))
    if duration<25:raise ValueError(f'Speech too short: {duration}')
    ff(['-i',OUT/'speech-full.wav','-af','apad','-t','30','-c:a','pcm_s16le',OUT/'speech.wav'])
    if duration<30:
        path=OUT/'speech-segments.json';timing=json.loads(path.read_text(encoding='utf-8'))
        timing[-1]['speech_end']=timing[-1]['end'];timing[-1]['end']=30
        path.write_text(json.dumps(timing,ensure_ascii=False,indent=2),encoding='utf-8')
    job=json.loads((SOURCE/'job.json').read_text(encoding='utf-8'))
    render_animation(job,OUT,30,lambda cmd,**kw:run(cmd,**kw))
def finalize():
    # Match global luminance/chroma to the source portrait, frame by frame.
    # Statistics use the whole frame, not face landmarks or face reshaping.
    cap=cv2.VideoCapture(str(OUT/'presenter.mp4'))
    w=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH));h=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT));fps=cap.get(cv2.CAP_PROP_FPS)
    ref=cv2.resize(cv2.imread(str(OUT/'portrait.png')),(w,h))
    lab=cv2.cvtColor(ref,cv2.COLOR_BGR2LAB).astype(np.float32)
    target_mean=lab.mean(axis=(0,1));target_std=lab.std(axis=(0,1))
    yy,xx=np.mgrid[:h,:w]
    radius=((xx-w*.48)/(w*.22))**2+((yy-h*.35)/(h*.23))**2
    feather=np.clip((1.4-radius)/.7,0,1).astype(np.float32)[...,None]
    def skin(image):
        ycc=cv2.cvtColor(image,cv2.COLOR_BGR2YCrCb)
        return (radius<.8)&(ycc[:,:,0]>60)&(ycc[:,:,1]>130)&(ycc[:,:,1]<185)&(ycc[:,:,2]>75)&(ycc[:,:,2]<140)
    target_skin=np.median(lab[skin(ref)],axis=0)
    p=subprocess.Popen(['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r',str(fps),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p',str(OUT/'presenter-color.mp4')],stdin=subprocess.PIPE)
    index=0;previous=None;seams=[]
    while True:
        ok,frame=cap.read()
        if not ok:break
        lab=cv2.cvtColor(frame,cv2.COLOR_BGR2LAB).astype(np.float32)
        mean=lab.mean(axis=(0,1));std=lab.std(axis=(0,1))
        gain=np.clip(target_std/np.maximum(std,1),.85,1.15)
        corrected=np.clip((lab-mean)*gain+target_mean,0,255)
        fixed=cv2.cvtColor(corrected.astype(np.uint8),cv2.COLOR_LAB2BGR)
        selected=skin(fixed)
        if selected.sum()>100:
            delta=np.clip(target_skin-np.median(corrected[selected],axis=0),[-12,-8,-8],[12,8,8])
            corrected=np.clip(corrected+feather*delta,0,255)
            fixed=cv2.cvtColor(corrected.astype(np.uint8),cv2.COLOR_LAB2BGR)
        # Four-frame dissolve after each reset prevents an instantaneous cut.
        offset=index%200
        if index>=200 and offset==0:anchor=previous.copy()
        if index>=200 and offset<4:
            alpha=(offset+1)/4
            fixed=cv2.addWeighted(anchor,1-alpha,fixed,alpha,0)
        if previous is not None and index in [399,400,401,402,403,404]:
            seams.append(dict(frame=index,mean_absolute_change=float(np.abs(fixed.astype(float)-previous).mean())))
        p.stdin.write(fixed.tobytes());previous=fixed;index+=1
    cap.release();p.stdin.close()
    if p.wait()!=0:raise RuntimeError('Color encoder failed')
    if index!=750:raise ValueError(f'Unexpected frames: {index}')
    final=OUT/'final-30s.mp4'
    ff(['-i',OUT/'background.mp4','-i',OUT/'presenter-color.mp4','-i',OUT/'speech.wav','-filter_complex','[1:v]scale=184:184:force_original_aspect_ratio=increase,crop=184:184,setsar=1,fps=30,drawbox=x=0:y=0:w=iw:h=ih:color=0xb9f66b:t=3[p];[0:v][p]overlay=x=W-w-42:y=H-h-66:shortest=1[v];[2:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]','-map','[v]','-map','[a]','-t','30','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k','-movflags','+faststart',final])
    ff(['-i',OUT/'presenter-color.mp4','-i',OUT/'speech.wav','-map','0:v','-map','1:a','-t','30','-c:v','copy','-c:a','aac','-movflags','+faststart',OUT/'presenter-review.mp4'])
    ff(['-ss','14','-i',ROOT/'.local/local-ai/output/ip-reanchor-30s/presenter.mp4','-ss','14','-i',OUT/'presenter-color.mp4','-filter_complex','[0:v][1:v]hstack=inputs=2[v]','-map','[v]','-t','4','-an',OUT/'seam-before-after.mp4'])
    from PIL import Image,ImageDraw
    sheet=Image.new('RGB',(w*4,h*2+60),'#101820');draw=ImageDraw.Draw(sheet)
    for i,t in enumerate([15,15.8,16,16.2,16.5,17,24.2,29.5]):
        path=OUT/f'frame-{t}.jpg';ff(['-ss',t,'-i',OUT/'presenter-color.mp4','-frames:v','1',path])
        x=(i%4)*w;y=(i//4)*(h+30);sheet.paste(Image.open(path),(x,y+30));draw.text((x+10,y+8),f'{t}s',fill='white')
    sheet.save(OUT/'color-contact-sheet.jpg')
    report=dict(speed=1.12,voice_mode='instruct2',color='per-frame portrait LAB statistics; bounded feathered face-region skin median correction; four-frame dissolve at resets',reset_times=[0,8,16,24],seam_changes=seams,checks={})
    for name in ['final-30s.mp4','presenter-review.mp4']:
        path=OUT/name
        probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type','-of','json',str(path)]))
        assert abs(float(probe['format']['duration'])-30)<.1
        assert {'video','audio'}<={s['codec_type'] for s in probe['streams']}
        run(['ffmpeg','-v','error','-i',path,'-f','null','-'],capture_output=True)
        report['checks'][name]={'duration':probe['format']['duration'],'full_decode':'passed'}
    (OUT/'acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))
if __name__=='__main__':
    (prepare if sys.argv[1]=='prepare' else finalize)()
