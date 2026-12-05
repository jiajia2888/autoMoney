"""Original-photo resets and approved color treatment for autoMoney jobs."""
import json
import math
from pathlib import Path
import subprocess


def stabilize(source, portrait, output, reset_seconds=8):
    import cv2
    import numpy as np
    cap=cv2.VideoCapture(str(source))
    w=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH));h=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT));fps=cap.get(cv2.CAP_PROP_FPS)
    if w<1 or h<1 or fps<=0:
        cap.release();raise ValueError('Invalid presenter video')
    expected=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ref=cv2.imread(str(portrait))
    if ref is None:
        cap.release();raise ValueError('Invalid portrait')
    ref=cv2.resize(ref,(w,h));lab=cv2.cvtColor(ref,cv2.COLOR_BGR2LAB).astype(np.float32)
    target_mean=lab.mean(axis=(0,1));target_std=lab.std(axis=(0,1))
    yy,xx=np.mgrid[:h,:w];radius=((xx-w*.48)/(w*.22))**2+((yy-h*.35)/(h*.23))**2
    feather=np.clip((1.4-radius)/.7,0,1).astype(np.float32)[...,None]
    def skin(image):
        ycc=cv2.cvtColor(image,cv2.COLOR_BGR2YCrCb)
        return (radius<.8)&(ycc[:,:,0]>60)&(ycc[:,:,1]>130)&(ycc[:,:,1]<185)&(ycc[:,:,2]>75)&(ycc[:,:,2]<140)
    selected=skin(ref)
    target_skin=np.median(lab[selected],axis=0) if selected.sum()>100 else None
    output=Path(output);temp=output.with_name(output.stem+'.part.mp4')
    p=subprocess.Popen(['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s',f'{w}x{h}','-r',str(fps),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p',str(temp)],stdin=subprocess.PIPE)
    index=0;previous=None;interval=round(reset_seconds*fps)
    try:
        while True:
            ok,frame=cap.read()
            if not ok:break
            lab=cv2.cvtColor(frame,cv2.COLOR_BGR2LAB).astype(np.float32)
            gain=np.clip(target_std/np.maximum(lab.std(axis=(0,1)),1),.85,1.15)
            corrected=np.clip((lab-lab.mean(axis=(0,1)))*gain+target_mean,0,255)
            fixed=cv2.cvtColor(corrected.astype(np.uint8),cv2.COLOR_LAB2BGR);selected=skin(fixed)
            if target_skin is not None and selected.sum()>100:
                delta=np.clip(target_skin-np.median(corrected[selected],axis=0),[-12,-8,-8],[12,8,8])
                fixed=cv2.cvtColor(np.clip(corrected+feather*delta,0,255).astype(np.uint8),cv2.COLOR_LAB2BGR)
            offset=index%interval
            if index>=interval and offset==0:anchor=previous.copy()
            if index>=interval and offset<4:
                alpha=(offset+1)/4;fixed=cv2.addWeighted(anchor,1-alpha,fixed,alpha,0)
            p.stdin.write(fixed.tobytes());previous=fixed;index+=1
        p.stdin.close()
        if p.wait()!=0 or index==0 or (expected>0 and index!=expected):raise RuntimeError('Presenter color export incomplete')
        temp.replace(output)
    finally:
        cap.release()
        if p.poll() is None:p.kill();p.wait()
        if not p.stdin.closed:p.stdin.close()
        temp.unlink(missing_ok=True)
    return dict(frames=index,fps=fps,reset_seconds=reset_seconds,color='portrait_lab_and_bounded_skin',transition_frames=4)


def render_stable(folder,look,total,run,wsl_path,progress):
    folder=Path(folder);work=folder/'presenter-work';work.mkdir(exist_ok=True)
    args=dict(prompt=look.get('prompt') or 'A woman speaking naturally to the camera, subtle lip movements, minimal head movement, steady camera and background.',steps=look.get('steps') or 5,seed=look.get('seed',43),image=wsl_path(folder/'portrait.png'),audio=wsl_path(folder/'speech.wav'),output_dir=wsl_path(work),reset_seconds=8,frames=49)
    config=work/'input.json';config.write_text(json.dumps(args,indent=2),encoding='utf-8')
    raw=work/'presenter.mp4';meta=work/'media.json'
    if not raw.exists() or not meta.exists():
        progress('正在生成稳定人物口播（每8秒回原图）',40)
        wrapper=Path(__file__).with_name('ip_reanchor_worker.sh')
        run(['wsl','-d','Ubuntu-22.04','--','bash',wsl_path(wrapper),wsl_path(config)],timeout=2*3600)
    data=json.loads(meta.read_text(encoding='utf-8'))
    if abs(data['duration']-total)>.1 or data['reset_times']!=[float(t) for t in range(0,math.ceil(total),8)]:raise ValueError('Presenter reset timeline mismatch')
    progress('正在统一人物颜色与平滑接缝',70)
    output=folder/'presenter.mp4'
    treatment=stabilize(raw,folder/'portrait.png',output)
    (folder/'presenter-settings.json').write_text(json.dumps({**treatment,'mode':'reanchor8','reset_times':data['reset_times']},indent=2),encoding='utf-8')
    return output
