"""Real browser / isolated fake platform; never contacts Bilibili."""
import asyncio
import socket
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from playwright.sync_api import expect, sync_playwright
from app.bilibili.server import create_app
from test_bilibili import COOKIE, BV1, FixtureClient, unthrottle


def main():
    with tempfile.TemporaryDirectory(prefix='bili-ui-') as directory:
        app=create_app(db_url=f'sqlite:///{Path(directory)/"ui.db"}',data_dir=directory,start_worker=False,client_factory=FixtureClient)
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error'))
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        for _ in range(100):
            if server.started:break
            time.sleep(.05)
        output=Path('test-results/bilibili');output.mkdir(parents=True,exist_ok=True)
        try:
            with sync_playwright() as p:
                installed = next((str(p) for p in [Path('C:/Program Files/Google/Chrome/Application/chrome.exe'), Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')] if p.is_file()), None)
                browser=p.chromium.launch(headless=True, **({'executable_path':installed} if installed else {}))
                page=browser.new_page(viewport={'width':1440,'height':1000})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{port}/bilibili')
                expect(page.locator('#page-title')).to_have_text('工作概览')
                page.get_by_role('navigation',name='B 站导航').get_by_role('link',name='账号池',exact=True).click()
                page.get_by_role('button',name='＋ 添加账号').click()
                page.locator('#account-form [name=name]').fill('界面验收账号')
                page.locator('#account-form [name=cookies]').fill(COOKIE)
                page.get_by_role('button',name='仅保存',exact=True).click()
                expect(page.locator('#view')).to_contain_text('界面验收账号')
                page.get_by_role('button',name='检测账号').click()
                expect(page.locator('#view .badge')).to_have_text('可用')
                page.screenshot(path=str(output/'accounts.png'),full_page=True)
                page.get_by_role('button',name='扫码登录',exact=True).click()
                expect(page.locator('#qr-dialog')).to_be_visible()
                expect(page.locator('#qr-image')).to_have_attribute('src',__import__('re').compile('data:image/svg'))
                page.locator('#cancel-login').click()
                expect(page.locator('#qr-dialog')).not_to_be_visible()
                page.get_by_role('navigation',name='B 站导航').get_by_role('link',name='采集任务',exact=True).click()
                page.locator('#new-task').click()
                page.locator('#task-form [name=target]').fill('界面测试')
                page.locator('#task-form [name=max_videos]').fill('1')
                page.locator('#task-form [name=max_comments]').fill('0')
                page.get_by_role('button',name='创建任务',exact=True).click()
                expect(page.locator('#view')).to_contain_text('界面测试')
                page.get_by_role('button',name='暂停',exact=True).click()
                expect(page.locator('#view .badge')).to_have_text('已暂停')
                page.get_by_role('button',name='恢复',exact=True).click()
                expect(page.locator('#view .badge')).to_have_text('等待调度')
                page.get_by_role('button',name='记录',exact=True).click()
                expect(page.locator('#task-detail')).to_contain_text('已创建 B 站任务')
                page.locator('#detail-dialog [data-close]').click()
                async def collect():
                    for _ in range(2):
                        unthrottle(app);await app.state.bilibili.worker.tick()
                with ThreadPoolExecutor(max_workers=1) as executor:
                    executor.submit(lambda: asyncio.run(collect())).result(timeout=20)
                page.get_by_role('button',name='结果',exact=True).click()
                expect(page.locator('#view')).to_contain_text('测试视频')
                expect(page.locator('#view')).to_contain_text('简介正文')
                with page.expect_download() as downloaded:
                    page.get_by_role('button',name='导出 CSV').click()
                downloaded.value.save_as(str(output/'videos.csv'))
                page.screenshot(path=str(output/'videos.png'),full_page=True)
                page.set_viewport_size({'width':390,'height':844})
                page.screenshot(path=str(output/'mobile.png'),full_page=True)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert not errors,errors
                browser.close()
            print('Bilibili browser smoke passed: accounts, QR, task forms, pause/resume, logs, content, CSV, mobile')
        finally:
            server.should_exit=True;thread.join(timeout=10)


if __name__=='__main__':main()
