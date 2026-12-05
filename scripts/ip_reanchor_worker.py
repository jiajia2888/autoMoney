"""Isolated identity-reset experiment using the existing EchoMimic environment.

Runs the upstream model loader read-only, replacing its renderer in this process
only. No upstream files, default marker, or production workflow are modified.
"""
import json
import math
from pathlib import Path
import runpy
import sys
import types


def plan_resets(duration, fps=25, reset_seconds=8, chunk_frames=49, context_frames=9):
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Invalid duration')
    total=math.ceil(duration*fps)
    interval=round(reset_seconds*fps)
    if interval<chunk_frames:
        raise ValueError('Reset interval too short')
    result=[]
    emitted=0
    while emitted<total:
        block=emitted//interval
        reset=emitted%interval==0
        context=0 if reset else min(context_frames,emitted-block*interval)
        keep=min(chunk_frames-context,total-emitted,(block+1)*interval-emitted)
        frames=max(9,1+math.ceil((context+keep-1)/4)*4)
        result.append(dict(start=emitted-context,output_start=emitted,trim=context,keep=keep,inference=frames,reset=reset))
        emitted+=keep
    return result


def render(args,pipeline,audio_encoder,feature_extractor,device,dtype):
    import gc
    import subprocess
    import imageio_ffmpeg
    import librosa
    import numpy as np
    from PIL import Image
    import torch
    from infer_flash import get_audio_embed,get_sample_size,loudness_norm
    from portrait_conditioning import cache_portrait_conditioning
    from src.utils import get_image_to_video_latent2,save_videos_grid

    folder=Path(args['output_dir']);folder.mkdir(parents=True,exist_ok=True)
    def progress(message,**values):
        path=folder/'progress.tmp'
        path.write_text(json.dumps(dict(message=message,**values),ensure_ascii=False),encoding='utf-8')
        path.replace(folder/'progress.json');print(message,flush=True)
    image=Image.open(args['image']).convert('RGB')
    audio,rate=librosa.load(args['audio'],sr=16000)
    duration=len(audio)/rate
    audio=loudness_norm(audio,rate)
    timeline=plan_resets(duration,reset_seconds=args.get('reset_seconds',8))
    height,width=get_sample_size(image,[512,512])
    stats,restore=cache_portrait_conditioning(pipeline,cache_masks=False)
    parts=folder/'parts';parts.mkdir(exist_ok=True)
    tail=None;files=[]
    try:
        for index,seg in enumerate(timeline):
            if seg['reset']:tail=None
            progress(f'Reanchor test {index+1}/{len(timeline)}',completed=index,total=len(timeline),reset=seg['reset'],output_start_seconds=seg['output_start']/25)
            frames=seg['inference'];start=round(seg['start']/25*rate);needed=math.ceil(frames/25*rate)
            chunk=audio[start:start+needed];chunk=np.pad(chunk,(0,max(0,needed-len(chunk))))
            embeds=get_audio_embed(chunk,feature_extractor,audio_encoder,frames,sr=rate,fps=25,device='cpu').to(device=device,dtype=dtype)
            neighbors=(torch.arange(frames).unsqueeze(1)+(torch.arange(5)-2).unsqueeze(0)).clamp(0,embeds.shape[0]-1)
            embeds=embeds[neighbors].unsqueeze(0).to(device=device)
            video,mask,clip=get_image_to_video_latent2(image,None,video_length=frames,sample_size=[height,width])
            trim=seg['trim']
            if trim:
                assert tail is not None and tail.shape[2]>=trim
                video[:,:,:trim]=tail[:,:,-trim:];mask[:,:,:trim]=0
            sample=pipeline(args['prompt'],num_frames=frames,negative_prompt='Gesture is bad. Bad hands.',audio_embeds=embeds,audio_scale=1.,height=height,width=width,generator=torch.Generator(device=device).manual_seed(args['seed']+index),guidance_scale=4.5,audio_guidance_scale=2.,num_inference_steps=args['steps'],video=video,mask_video=mask,clip_image=clip,shift=5.).videos
            kept=sample[:,:,trim:trim+seg['keep']].cpu()
            history=kept if tail is None else torch.cat((tail,kept),dim=2)
            tail=history[:,:,-9:].clone();del history
            target=parts/f'part_{index:05d}.mp4'
            save_videos_grid(kept,str(target),fps=25,color_transfer_post_process=False)
            files.append(target.name)
            del sample,kept,embeds,video,mask,clip
            gc.collect();torch.cuda.empty_cache()
            progress(f'Completed {index+1}/{len(timeline)}',completed=index+1,total=len(timeline))
    finally:restore()
    manifest=parts/'concat.txt';manifest.write_text(''.join(f"file '{f}'\n" for f in files),encoding='utf-8')
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-y','-v','warning','-f','concat','-safe','0','-i',str(manifest),'-i',args['audio'],'-map','0:v:0','-map','1:a:0','-c:v','libx264','-preset','fast','-crf','18','-r','25','-c:a','aac','-t',str(duration),'-movflags','+faststart',str(folder/'presenter.mp4')],check=True)
    (folder/'media.json').write_text(json.dumps(dict(duration=duration,width=width,height=height,fps=25,timeline=timeline,segments=len(timeline),reset_seconds=args.get('reset_seconds',8),reset_times=[s['output_start']/25 for s in timeline if s['reset']],identity_reference='original portrait at each reset; tail9 only within reset interval',conditioning_cache=stats),indent=2),encoding='utf-8')
    progress('Presenter complete',completed=len(timeline),total=len(timeline))


if __name__=='__main__':
    sys.dont_write_bytecode=True
    own=Path(__file__).resolve().parent
    sys.path=[p for p in sys.path if Path(p or '.').resolve()!=own]
    sys.path.insert(0,'/mnt/d/digital-human/workbench')
    adapter=types.ModuleType('video_render');adapter.render=render
    sys.modules['video_render']=adapter
    runpy.run_path('/mnt/d/digital-human/workbench/video_worker.py',run_name='__main__')
