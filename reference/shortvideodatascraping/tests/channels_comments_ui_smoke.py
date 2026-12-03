"""Real browser + workbench HTTP flow; native responses simulated, no public posts."""
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from playwright.sync_api import expect, sync_playwright
from app.db import Comment, Node, Video
from app.main import create_app
from app.worker import normalized_video


class Native:
    calls = []
    fail = False
    ready = 1
    unresolved = False

    def __init__(self, node, token):
        pass

    async def close(self):
        pass

    async def request(self, path, body=None):
        Native.calls.append((path, body))
        if path == 'status':
            return {'ready_clients':Native.ready}
        if path == 'preview':
            return {'state':'preview','preview_id':'fixture-preview-secret-' + str(len(Native.calls)), 'expires_in_seconds':300,
                'identity':{'username':'me@finder','nickname':'联调身份','role_type':1},
                'target':{'object_id':body['object_id'],'author':'测试作者','author_id':'author@finder','description':'测试视频文案'},
                'content':body['content'],'reply_comment_id':body['reply_comment_id']}
        if path == 'publish':
            if Native.fail:
                raise ConnectionError('simulated disconnect')
            return {'state':'submitted','comment_id':str(90000+len(Native.calls)),'platform_ret':0}
        if path.startswith('requests/'):
            return {'state':'unknown'} if Native.unresolved else {'state':'submitted','comment_id':'99999'}
        raise AssertionError(path)


def main():
    os.environ['CHANNELS_ADMIN_TOKEN'] = 'comment-ui-test'
    output = Path('test-results/channels-comments')
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='channels-comments-ui-') as directory:
        app = create_app(data_dir=directory,start_worker=False,comment_client_factory=Native)
        with app.state.factory.begin() as session:
            session.add(Node(id='node1',name='本机微信',base_url='http://127.0.0.1:2026',secret=''))
            session.add(Video(**normalized_video({'id':'12345','objectNonceId':'nonce','objectDesc':{'description':'测试视频文案'},'contact':{'nickname':'测试作者','username':'author@finder'}})))
            session.flush()
            session.add(Comment(video_id='12345',id='67890',nickname='评论者甲',content='一级评论内容',raw={},collected_at=time.time()))
            session.add(Comment(video_id='12345',id='67891',root_id='67890',nickname='评论者乙',content='嵌套回复内容',raw={},collected_at=time.time()))
        def cooldown():
            with app.state.factory.begin() as session:
                session.get(Node,'node1').next_request_at=0
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); port = sock.getsockname()[1]
        origin=f'http://127.0.0.1:{port}'
        server = uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error',access_log=False))
        thread=threading.Thread(target=server.run,daemon=True); thread.start()
        try:
            for _ in range(100):
                if server.started: break
                time.sleep(.05)
            assert server.started
            with sync_playwright() as pw:
                chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
                browser=pw.chromium.launch(headless=True,**({'executable_path':str(chrome)} if chrome.exists() else {}))
                try:
                    page=browser.new_page(viewport={'width':1440,'height':1000})
                    login = page.request.post(origin+'/auth/login', data={'key':'comment-ui-test'})
                    assert login.ok, 'Test workbench login failed'
                    errors=[]; page.on('pageerror',lambda error:errors.append(str(error)))
                    page.goto(origin+'/#comments')
                    expect(page.locator('#comment-list button').filter(has_text='回复')).to_have_count(2)
                    page.screenshot(path=str(output/'comments-desktop.png'),full_page=True)
                    page.get_by_role('button',name='回复',exact=True).click()
                    expect(page.locator('#comment-compose-reply')).to_contain_text('评论者甲：一级评论内容')
                    expect(page.locator('#comment-compose-video')).to_have_value('12345')
                    expect(page.locator('#comment-preview-button')).to_have_text('预览回复')
                    expect(page.locator('#comment-publish-button')).to_be_hidden()
                    assert not Native.calls
                    page.locator('#comment-compose-content').fill('回复联调 <img src=x onerror=alert(1)>')
                    page.locator('#comment-preview-button').click()
                    expect(page.locator('#comment-compose-preview')).to_contain_text('联调身份')
                    assert page.locator('#comment-compose-preview img').count()==0
                    assert not any(path=='publish' for path,body in Native.calls)
                    assert Native.calls[-1][1]['reply_comment_id']=='67890'
                    page.screenshot(path=str(output/'reply-preview.png'),full_page=True)
                    # Editing invalidates approval of the previous exact content.
                    page.locator('#comment-compose-content').fill('修改后的回复')
                    expect(page.locator('#comment-publish-button')).to_be_hidden()
                    cooldown(); page.locator('#comment-preview-button').click()
                    expect(page.locator('#comment-publish-button')).to_be_enabled()
                    cooldown(); page.locator('#comment-publish-button').click()
                    expect(page.locator('#comment-compose-result')).to_contain_text('平台已返回评论 ID')
                    assert len([p for p,b in Native.calls if p=='publish'])==1
                    page.locator('#comment-compose-dialog [data-comment-close]').first.click()
                    page.get_by_role('button',name='回复主评论',exact=True).click()
                    expect(page.locator('#comment-compose-reply')).to_contain_text('评论者甲：一级评论内容')
                    page.locator('#comment-compose-dialog [data-comment-close]').first.click()
                    page.locator('.sidebar a[href="#videos"]').click()
                    page.locator('#video-list [data-comment-compose]').click()
                    expect(page.locator('#comment-compose-title')).to_have_text('发评论')
                    expect(page.locator('#comment-preview-button')).to_have_text('预览评论')
                    page.locator('#comment-compose-content').fill('主评论联调')
                    cooldown(); page.locator('#comment-preview-button').click()
                    expect(page.locator('#comment-publish-button')).to_be_enabled()
                    assert Native.calls[-1][1]['reply_comment_id']==''
                    Native.fail=True; Native.unresolved=True
                    cooldown(); page.locator('#comment-publish-button').click()
                    expect(page.locator('#comment-compose-result')).to_contain_text('不要重新发送')
                    expect(page.locator('#comment-publish-button')).not_to_be_visible()
                    writes=len([p for p,b in Native.calls if p=='publish'])
                    page.locator('#comment-check-result').click()
                    expect(page.locator('#comment-compose-result')).to_contain_text('不要重新发送')
                    assert len([p for p,b in Native.calls if p=='publish'])==writes
                    page.locator('#comment-compose-dialog [data-comment-close]').first.click()
                    page.goto(origin+'/#outbox')
                    expect(page.locator('#publication-list')).to_contain_text('结果待核对')
                    page.screenshot(path=str(output/'outbox-desktop.png'),full_page=True)
                    Native.fail=False; Native.unresolved=False
                    page.locator('[data-comment-check]').click()
                    expect(page.locator('#publication-list')).not_to_contain_text('结果待核对')
                    assert len([p for p,b in Native.calls if p=='publish'])==writes
                    page.set_viewport_size({'width':390,'height':844})
                    page.screenshot(path=str(output/'outbox-mobile.png'),full_page=True)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    page.locator('#outbox-page [data-comment-compose]').click()
                    page.locator('#comment-compose-video').select_option('12345')
                    page.locator('#comment-compose-content').fill('连接失败预览')
                    Native.ready=0; cooldown()
                    page.locator('#comment-preview-button').click()
                    expect(page.locator('#comment-compose-error')).to_contain_text('独立视频号窗口')
                    expect(page.locator('#comment-publish-button')).to_be_hidden()
                    page.screenshot(path=str(output/'compose-mobile.png'),full_page=True)
                    assert page.locator('#comment-compose-dialog').bounding_box()['width']<=390
                    assert not errors, errors
                    print('PASS: reply, parent target, video comment, preview invalidation, escaping, durable unknown result, safe receipt query, offline guidance, mobile layout; no real public posts')
                finally: browser.close()
        finally:
            server.should_exit=True; thread.join(timeout=8)


if __name__=='__main__':main()
