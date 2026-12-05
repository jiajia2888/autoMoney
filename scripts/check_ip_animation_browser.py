"""Submit the user's authorized first animation through the real autoMoney UI."""
import json
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent.parent

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--submit',action='store_true',help='Explicitly submit ONE real GPU generation; omit for read-only UI checks')
    args=parser.parse_args()
    copy=json.loads((ROOT/'.local/local-ai/animation-test-copy.json').read_text(encoding='utf-8'))
    story=json.loads((ROOT/'.local/local-ai/output/semantic-ip-first/storyboard.json').read_text(encoding='utf-8'))
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        page=browser.new_page(viewport={'width':1440,'height':1100})
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto('http://127.0.0.1:9011/',wait_until='domcontentloaded')
        page.locator('nav [data-view="localai"]').click()
        page.locator('#ipVideoSubmit').wait_for()
        page.wait_for_function("!document.getElementById('ipVideoSubmit').disabled")
        assert page.locator('#ipVideoError').inner_text()==''
        assert page.locator('#ipVideoStyle').input_value()=='animation'
        assert page.locator('#ipVideoMaterials').is_disabled()
        assert page.locator('#ipProfileName').input_value()=='康英'
        assert page.locator('#ipPortraitPreview').evaluate('(img)=>img.complete&&img.naturalWidth>0')
        page.locator('[data-ip-copy-title="0"]').fill(copy['title'])
        page.locator('[data-ip-copy-text="0"]').fill(copy['text'])
        if not args.submit:
            page.screenshot(path=str(ROOT/'.local/checks/ip-animation-current.png'),full_page=True)
            assert not errors,errors
            browser.close()
            print('PASS live profile/portrait/animation mode/full-text UI; no generation submitted')
            return

        def with_agent_plan(route):
            data=route.request.post_data_json
            assert len(data['copies'])==1 and data['copies'][0]['text']==copy['text']
            data['copies'][0]['animation_plan']=story
            route.continue_(post_data=json.dumps(data,ensure_ascii=False),headers={**route.request.headers,'content-type':'application/json'})

        page.route('**/api/v1/local-ai/video/batches',with_agent_plan)
        with page.expect_response(lambda r:'/video/batches' in r.url and r.request.method=='POST') as response:
            page.locator('#ipVideoSubmit').click()
        result=response.value.json()
        assert result['code']==0,result
        job=result['data'][0]
        assert job['style']=='animation' and not job['materials']
        (ROOT/'.local/local-ai/animation-test-job.json').write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8')
        page.wait_for_function("document.getElementById('ipVideoNotice').textContent.includes('已加入')")
        page.screenshot(path=str(ROOT/'.local/checks/ip-animation-submitted.png'),full_page=True)
        assert not errors,errors
        browser.close()
        print('PASS real UI, saved profile, source portrait, full text submitted with Agent storyboard; job='+job['id'])

if __name__=='__main__':main()
