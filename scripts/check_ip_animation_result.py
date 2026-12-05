"""Read-only acceptance of the authorized first video's real result."""
import json
from pathlib import Path
import subprocess
import requests
from PIL import Image, ImageOps, ImageDraw
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent.parent

def main():
    job=json.loads((ROOT/'.local/local-ai/animation-test-job.json').read_text(encoding='utf-8'))
    folder=ROOT/'.local/local-ai/video-queue'/job['id']
    session=requests.Session();session.trust_env=False
    api='http://127.0.0.1:9011/api/v1/local-ai'
    response=session.get(api+'/video/jobs',timeout=10);response.raise_for_status()
    row=next(x for x in response.json()['data'] if x['job']['id']==job['id'])
    assert row['job']['state']=='success',row['job']['message']
    result=json.loads((folder/'result.json').read_text(encoding='utf-8'))
    video=folder/'final.mp4'
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type,width,height,duration','-of','json',str(video)]))
    stream=next(x for x in probe['streams'] if x['codec_type']=='video')
    assert (stream['width'],stream['height'])==(720,1280),probe
    assert any(x['codec_type']=='audio' for x in probe['streams']),probe
    assert abs(float(probe['format']['duration'])-result['duration'])<0.15
    subprocess.run(['ffmpeg','-v','error','-i',str(video),'-f','null','-'],check=True,capture_output=True)
    frames=[]
    for i,time in enumerate((1,22,48,72,90)):
        out=folder/f'check-{i}.png'
        subprocess.run(['ffmpeg','-y','-v','error','-ss',str(time),'-i',str(video),'-frames:v','1',str(out)],check=True,capture_output=True)
        im=Image.open(out).convert('RGB');im.thumbnail((288,512));frames.append(im.copy())
    sheet=Image.new('RGB',(288*len(frames),540),'#0b1423');draw=ImageDraw.Draw(sheet)
    for i,im in enumerate(frames):sheet.paste(im,(i*288,28));draw.text((i*288+10,8),str((1,22,48,72,90)[i])+'s',fill='white')
    sheet.save(folder/'contact-sheet.jpg')
    url=api+f'/video/jobs/{job["id"]}/file/video'
    check=session.get(url,headers={'Range':'bytes=0-1023'},timeout=15)
    assert check.status_code==206 and 'video/mp4' in check.headers.get('Content-Type',''),check.status_code
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1100})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:9011/',wait_until='domcontentloaded')
        page.locator('nav [data-view="localai"]').click()
        button=page.locator(f'[data-ip-job-play="{job["id"]}"]')
        button.wait_for();button.click()
        page.wait_for_function("() => {const v=document.querySelector('#ipVideoJobs video');return v&&v.readyState>=1&&v.videoWidth===720&&v.videoHeight===1280}")
        page.locator('#ipVideoJobs video').evaluate('(v)=>v.pause()')
        page.screenshot(path=str(ROOT/'.local/checks/ip-animation-completed.png'),full_page=True)
        assert not errors,errors
        browser.close()
    report={'job_id':job['id'],'state':'success','duration':result['duration'],'width':720,'height':1280,'full_decode':'passed','http_range':'passed','browser_preview':'passed','page_errors':errors}
    (folder/'acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
