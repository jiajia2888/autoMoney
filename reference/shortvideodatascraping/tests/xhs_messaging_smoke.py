"""Real Chrome tests of the IM adapter and UI, with all platform IO local."""
import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from playwright.async_api import Route, async_playwright, expect
from app.main import create_app
from app.xhs.browser import Browser
from app.xhs.data import XhsError, storage_state
from app.xhs.im_browser import IMBrowser, SEND_PATH
from app.xhs.models import Account

OWN, PEER = "c" * 24, "a" * 24


def document(*, identity=OWN, wrong_model=False, malformed=False, no_id=False):
    state = {"user": {"userInfo": {"userId": identity, "nickname": "测试账号"}}}
    script = r"""
      const sdk={
        getChatList:async()=>({code:0,success:true,data:{chats:[],total:0}}),
        getChatMessageHistory:async()=>({code:0,success:true,data:[]}),
        getChatInfoV3:async({chatUserIds:id})=>({code:0,success:true,data:{[id]:{id,nickname:'离线收件人'}}}),
        sendMessage:async body=>await (await fetch('https://edith.xiaohongshu.com/api/im/web/short_link/send_message',
          {method:'POST',body:JSON.stringify(body)})).json()
      };
      const client={currentUserId:OWN,sdk,dispatcher:null,isLonglinkAvailable:async()=>true};
      const Model={createOutgoing:e=>({senderId:e.myUid,receiverId:WRONG?'wrong':e.identity,
        chatId:e.identity,isGroupChat:e.isGroupChat,content:e.content})};
      const store={sendMsgInner:async(model,params)=>{
        if(await client.isLonglinkAvailable())throw Error('WebSocket path was used');
        if(params.receiver!==PEER || JSON.parse(params.content).content!=='离线私信\n测试')throw Error('Wrong recipient/content');
        try{const raw=await sdk.sendMessage(MALFORMED?{wrong:'format'}:{message:'fixture-encrypted-body'});
          return {success:raw.code===0};}catch{return {success:false};}
      }};
      window.webpackChunkxhs_pc_web=[];
      window.webpackChunkxhs_pc_web.push=e=>e[2](id=>({65289:{V:{getInstance:()=>client}},50033:{M:Model},57727:{i:()=>store}}[id]));
    """.replace("OWN", json.dumps(OWN)).replace("PEER", json.dumps(PEER)).replace("WRONG", json.dumps(wrong_model)).replace("MALFORMED", json.dumps(malformed))
    return '<!doctype html><meta charset="utf-8"><body>本地私信页面<script>window.__INITIAL_STATE__=' + json.dumps(state) + ';' + script + '</script>'


async def adapter_checks(chromium):
    for mode in ("check", "send", "reject", "missing-ack", "wrong-user", "wrong-model", "malformed"):
        context = await chromium.new_context(service_workers="block")
        escaped, submitted, native = [], [], []

        async def fixture(route):
            if route.request.method not in ("GET", "HEAD", "OPTIONS"):
                escaped.append(route.request.url)
                return await route.abort()
            await route.fulfill(status=200, content_type="text/html", body=document(
                identity="wrong" if mode == "wrong-user" else OWN, wrong_model=mode == "wrong-model", malformed=mode == "malformed"))

        await context.route("**/*", fixture)
        browser = Browser()
        browser.context, browser.page = context, await context.new_page()
        adapter = IMBrowser(browser, OWN)
        job = {"id":"fixture-job", "peer_id":PEER, "user_id":OWN, "nickname":"测试", "content":"离线私信\n测试"}

        async def local_native(route, **kwargs):
            assert submitted == [True], "Write left before the persistent uncertainty boundary"
            native.append(route.request.url)
            body = {"code":-1,"success":False,"msg":"对方限制接收私信"} if mode == "reject" else {
                "code":0,"success":True,"data":{} if mode == "missing-ack" else {"messageId":"remote-message-1"}}
            await route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        try:
            with patch.object(Route, "continue_", local_native):
                await adapter.open()
                result = await adapter.send(job, lambda: submitted.append(True), dry_run=mode == "check")
            assert mode in ("check", "send"), mode
            if mode == "check":
                assert result["blocked"] and not submitted and not native
            else:
                assert result["message_id"] == "remote-message-1" and len(native) == 1
        except Exception as exc:
            assert mode not in ("check", "send"), (mode, str(exc))
            if mode == "reject":
                assert isinstance(exc, XhsError) and exc.rejected and "对方限制" in str(exc)
            if mode in ("wrong-user", "wrong-model", "malformed"):
                assert not submitted and not native
        # SDK retries and unrelated writes stay blocked even after the operation.
        await browser.page.evaluate("fetch('https://edith.xiaohongshu.com" + SEND_PATH + "',{method:'POST',body:'{}'}).catch(()=>{})")
        await asyncio.sleep(.15)
        assert not escaped, escaped
        assert len(submitted) <= 1
        await context.close()


class LocalBrowser:
    def __init__(self, state=None):
        self.state, self.context = state, self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def storage_state(self):
        return self.state


class LocalIM:
    calls = 0

    def __init__(self, browser, user_id):
        pass

    async def open(self):
        pass

    async def sync(self, peer=""):
        return {"conversations":[{"peer_id":PEER,"nickname":"联系人<script>bad</script>"}],"messages":[
            {"id":"incoming-1","senderId":PEER,"receiverId":OWN,"createdAt":1700000000000,"content":'{"content":"私密历史内容<script>bad</script>","contentType":1}'}] if peer else [],
            "complete":True,"scope":"history" if peer else "conversations","reason":"已读取会话"}

    async def send(self, job, before_submit, *, dry_run=False):
        if dry_run:
            return {"blocked":True,"nickname":"联系人<script>bad</script>","peer_id":PEER,"request_path":SEND_PATH}
        before_submit()
        type(self).calls += 1
        return {"message_id":"local-sent-1","nickname":"联系人<script>bad</script>"}


async def ui_checks(chromium):
    with tempfile.TemporaryDirectory(prefix="xhs-im-ui-") as directory:
        app = create_app(db_url=f"sqlite:///{directory}/test.db", data_dir=directory, start_worker=False, xhs_browser_factory=LocalBrowser)
        with app.state.factory.begin() as session:
            session.add(Account(id="local-account",name="私信测试账号",user_id=OWN,state="ready",interval=0,
                secret=app.state.xhs.worker.encode(storage_state("web_session=local-fixture"))))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1",0));port=listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_level="error"))
        thread = threading.Thread(target=server.run,daemon=True)
        with patch("app.xhs.messaging.IMBrowser",LocalIM):
            thread.start()
            for _ in range(100):
                if server.started: break
                await asyncio.sleep(.05)
            context = await chromium.new_context(viewport={"width":1440,"height":1000})
            page = await context.new_page();errors=[]
            page.on("pageerror",lambda exc:errors.append(str(exc)))
            try:
                await page.goto(f"http://127.0.0.1:{port}/xhs#messages")
                await expect(page.locator('#page-title')).to_have_text('私信')
                await expect(page.locator('#dm-account')).to_have_value('local-account')
                await page.get_by_role('button',name='同步会话',exact=True).click()
                await page.locator('[data-dm=conversation]').click()
                await page.get_by_role('button',name='同步最近消息').click()
                await expect(page.locator('#dm-history')).to_contain_text('私密历史内容<script>bad</script>')
                await page.get_by_role('button',name='写回复',exact=True).click()
                await expect(page.locator('#dm-compose-peer')).to_have_value(PEER)
                await page.locator('#dm-compose-content').fill('界面私信正文<script>bad</script>')
                await page.get_by_role('button',name='保存草稿并预览').click()
                await expect(page.locator('#dm-detail')).to_contain_text('界面私信正文<script>bad</script>')
                await page.get_by_role('button',name='检查发送通道',exact=True).click()
                await expect(page.locator('#dm-detail-status')).to_contain_text('尚未发送')
                assert LocalIM.calls == 0
                await page.get_by_role('button',name='确认发送私信',exact=True).click()
                await expect(page.locator('#dm-detail-status')).to_contain_text('成功回执')
                assert LocalIM.calls == 1
                await page.locator('#dm-detail-dialog [data-close]').first.click()
                await expect(page.locator('#dm-outbox')).to_contain_text('已发送')
                Path('test-results/xhs').mkdir(parents=True,exist_ok=True)
                await page.screenshot(path='test-results/xhs/messages-ui.png',full_page=True)
                await page.set_viewport_size({"width":390,"height":844})
                await page.screenshot(path='test-results/xhs/messages-ui-mobile.png',full_page=True)
                assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile overflow'
                assert not await page.locator('#messages-page script, #dm-detail script').count()
                assert not errors,errors
            finally:
                await context.close();server.should_exit=True
                await asyncio.to_thread(thread.join,5)


async def main():
    async with async_playwright() as p:
        executable=os.getenv('XHS_BROWSER_EXECUTABLE')
        browser=await p.chromium.launch(headless=True,**({'executable_path':executable} if executable else {}))
        try:
            await adapter_checks(browser)
            await ui_checks(browser)
        finally:await browser.close()
    print('XHS IM adapter and UI checks passed; no platform messages sent.')


if __name__=='__main__':asyncio.run(main())
