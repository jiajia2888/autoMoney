"""Compose the completed 30-second identity experiment and review evidence."""
import json
from pathlib import Path
import subprocess
from PIL import Image,ImageDraw,ImageFont,ImageOps

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'.local/local-ai/output/ip-reanchor-30s'
SOURCE=ROOT/'.local/local-ai/video-queue/7ac7d1d80e58f4f8015af3ebf76252c9'


def run(args):
    subprocess.run(['ffmpeg','-y','-v','error',*map(str,args)],check=True)


def main():
    meta=json.loads((OUT/'media.json').read_text(encoding='utf-8'))
    assert meta['reset_times']==[0,8,16,24]
    final=OUT/'final-30s.mp4'
    # Reuse the original normalized AAC track unchanged. Only the person changes.
    run(['-i',SOURCE/'background.mp4','-i',OUT/'presenter.mp4','-i',SOURCE/'final.mp4','-filter_complex','[1:v]scale=184:184:force_original_aspect_ratio=increase,crop=184:184,setsar=1,fps=30,drawbox=x=0:y=0:w=iw:h=ih:color=0xb9f66b:t=3[p];[0:v][p]overlay=x=W-w-42:y=H-h-66:shortest=1[v]','-map','[v]','-map','2:a:0','-t','30','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',final])
    labels=Image.new('RGBA',(1344,64),'#0b1423');draw=ImageDraw.Draw(labels)
    font=ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc',25)
    for i,text in enumerate(['原始照片','旧：持续继承尾帧','新：每8秒回到原图']):draw.text((i*448+24,16),text,font=font,fill='white')
    labels.save(OUT/'comparison-labels.png')
    compare=OUT/'comparison-30s.mp4'
    chain='[0:v]scale=448:576:force_original_aspect_ratio=increase,crop=448:576,setsar=1,fps=25[a];[1:v]scale=448:576,setsar=1,fps=25[b];[2:v]scale=448:576,setsar=1,fps=25[c];[a][b][c]hstack=inputs=3,pad=1344:640:0:64:color=0x0b1423[base];[base][3:v]overlay=0:0[v]'
    run(['-loop','1','-i',OUT/'portrait.png','-i',SOURCE/'presenter.mp4','-i',OUT/'presenter.mp4','-i',OUT/'comparison-labels.png','-i',SOURCE/'final.mp4','-filter_complex',chain,'-map','[v]','-map','4:a:0','-t','30','-c:v','libx264','-preset','fast','-crf','19','-pix_fmt','yuv420p','-c:a','copy','-movflags','+faststart',compare])
    images=[]
    for t in [1,7.8,8.2,15.8,16.2,23.8,24.2,29.5]:
        path=OUT/f'compare-{t}.jpg'
        run(['-ss',t,'-i',compare,'-frames:v','1',path])
        image=Image.open(path).convert('RGB');image.thumbnail((672,320));images.append((t,image.copy()))
    sheet=Image.new('RGB',(1344,4*350),'#0b1423');draw=ImageDraw.Draw(sheet)
    for i,(t,image) in enumerate(images):
        x=(i%2)*672;y=(i//2)*350
        draw.text((x+10,y+4),f'{t}s',font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18),fill='white');sheet.paste(image,(x,y+28))
    sheet.save(OUT/'comparison-contact-sheet.jpg')
    report={'reset_times':meta['reset_times'],'seconds':30,'voice':'unchanged original AAC track','checks':{}}
    for video in (final,compare):
        data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,width,height','-of','json',str(video)]))
        assert abs(float(data['format']['duration'])-30)<.1,data
        assert {'video','audio'}<={s['codec_type'] for s in data['streams']}
        subprocess.run(['ffmpeg','-v','error','-i',str(video),'-f','null','-'],check=True,capture_output=True)
        report['checks'][video.name]={'duration':data['format']['duration'],'full_decode':'passed'}
    (OUT/'acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
