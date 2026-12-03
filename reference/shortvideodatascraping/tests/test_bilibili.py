import asyncio
import hashlib
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.bilibili.client import Client, sign
from app.bilibili.data import BiliError, cookies, metric, target
from app.bilibili.models import Account, Comment, Task, TaskComment, Video
from app.bilibili.server import create_app


BV1, BV2 = "BV1xx411c7mD", "BV1Q541167Qg"
COOKIE = "SESSDATA=fixture-private-session; bili_jct=fixture-private-csrf; DedeUserID=123"


def raw_video(identity=BV1):
    return {"bvid": identity, "aid": 170001, "title": "=测试视频", "desc": "简介正文", "owner": {"mid": 5, "name": "UP 主"}, "pubdate": 1700000000, "pages": [{"cid": 456, "page": 1, "part": "第一 P"}], "stat": {"reply": 3, "like": 0}}


def raw_comment(identity, **extra):
    return {"rpid_str": str(identity), "member": {"mid": 8, "uname": "评论用户"}, "content": {"message": "=评论正文"}, "ctime": 1700000000, "like": 0, **extra}


class FixtureClient:
    failure = None
    reply_pages = []
    login_complete = False
    identity = "123"

    def __init__(self, state=None, interval=0):
        self.saved = state or cookies(COOKIE)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def state(self):
        return self.saved

    async def check(self):
        if self.failure:
            raise self.failure
        return {"user_id": self.identity, "nickname": "测试账号"}

    async def qr(self):
        return {"url": "https://passport.bilibili.com/test-login", "qrcode_key": "fixture-poll-key"}

    async def poll(self, key):
        return {"code": 0 if self.login_complete else 86101}

    async def discover(self, kind, value, page):
        if self.failure:
            raise self.failure
        return {"ids": [BV1, BV1, BV2], "end": True}

    async def detail(self, url):
        return {"video": raw_video(BV2 if BV2 in url else BV1), "part": 1}

    async def comments(self, aid, cursor):
        return {"replies": [raw_comment(100, rcount=2)], "cursor": {"is_end": True, "pagination_reply": {"next_offset": ""}}}

    async def replies(self, aid, root, page):
        FixtureClient.reply_pages.append(page)
        return {"replies": [raw_comment(100+page, parent=100)], "page": {"num": page, "size": 1, "count": 2}}

    async def download(self, bvid, cid, temporary):
        data = b'\x00\x00\x00\x18ftypisomfixture-video'
        temporary.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(data)
        return {"state": "saved", "path": str(temporary.resolve()), "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "cid": cid}


@pytest.fixture
def bili(tmp_path):
    FixtureClient.failure, FixtureClient.reply_pages, FixtureClient.login_complete, FixtureClient.identity = None, [], False, "123"
    app = create_app(db_url=f"sqlite:///{tmp_path/'bili.db'}", data_dir=tmp_path, start_worker=False, client_factory=FixtureClient)
    with TestClient(app, headers={"X-Requested-With": "channels-console"}) as client:
        yield app, client


def account(client, **extra):
    result = client.post('/api/bilibili/accounts', json={"name": "测试账号", "cookies": COOKIE, "interval": 3, **extra})
    assert result.status_code == 201, result.text
    identity = result.json()['id']
    assert client.post(f'/api/bilibili/accounts/{identity}/check').json()['state'] == 'ready'
    return identity


def task(client, **extra):
    result = client.post('/api/bilibili/tasks', json={"kind": "url", "target": BV1, "max_comments": 3, **extra})
    assert result.status_code == 201, result.text
    return result.json()['id']


def unthrottle(app):
    with app.state.factory.begin() as session:
        for item in session.scalars(select(Account)).all():
            item.next_at = 0
        for item in session.scalars(select(Task)).all():
            item.available_at = 0


async def run_task(app, client, tid, max_steps=25):
    worker = app.state.bilibili.worker
    for _ in range(max_steps):
        unthrottle(app)
        await worker.tick()
        result = client.get('/api/bilibili/tasks/' + tid).json()
        if result['status'] in ('succeeded', 'partial', 'failed'):
            return result
    raise AssertionError(result)


def test_credentials_encrypted_deduplicated_and_never_returned(bili):
    app, client = bili
    aid = account(client)
    assert 'fixture-private' not in client.get('/api/bilibili/accounts').text
    with app.state.factory() as session:
        item = session.get(Account, aid)
        assert 'fixture-private' not in item.secret
        assert app.state.bilibili.worker.decode(item)['SESSDATA'] == 'fixture-private-session'
    assert client.post('/api/bilibili/accounts', json={'name':'重复', 'cookies':COOKIE}).status_code == 409


@pytest.mark.parametrize('value', ['private', '[]', '{"cookies":"private"}', '[{"name":"SESSDATA","value":123}]', 'SESSDATA=', 'SESSDATA=private\r\nheader', '[{"name":"SESSDATA","value":"private","domain":"evil.example"}]'])
def test_bad_cookies_sanitized(bili, value):
    _, client = bili
    result = client.post('/api/bilibili/accounts', json={'name':'账号', 'cookies':value})
    assert result.status_code == 422
    assert 'private' not in result.text


@pytest.mark.parametrize('value', ['https://www.bilibili.com.evil.example/video/'+BV1, 'https://user@www.bilibili.com/video/'+BV1, 'https://www.bilibili.com:443/video/'+BV1, 'https://localhost/video/'+BV1, 'https://www.bilibili.com/video/'+BV1+'?p=0', 'https://space.bilibili.com/123'])
def test_invalid_urls(value):
    with pytest.raises(ValueError):
        target(value, 'url')


def test_valid_targets_and_nullable_counts():
    assert target(BV1,'url').endswith(BV1)
    assert target('av170001','url').endswith('av170001')
    assert target('分享 https://b23.tv/abc123 快来看','url') == 'https://b23.tv/abc123'
    assert target('https://space.bilibili.com/123/upload/video','creator') == '123'
    assert metric(None) is None and metric(True) is None and metric(0) == 0


@pytest.mark.asyncio
async def test_flow_replies_limits_and_export(bili):
    app, client = bili
    aid = account(client)
    tid = task(client, account_id=aid)
    result = await run_task(app, client, tid)
    assert result['status'] == 'succeeded' and result['videos'] == 1 and result['comments'] == 3
    assert FixtureClient.reply_pages == [1,2]
    content = client.get('/api/bilibili/content/comments', params={'task_id':tid}).json()
    assert content['total'] == 3
    reply = next(c for c in content['items'] if c['id']=='101')
    assert reply['root_id'] == reply['parent_id'] == '100'
    csv = client.get('/api/bilibili/export/videos', params={'task_id':tid})
    assert csv.content.startswith(b'\xef\xbb\xbf') and "'=测试视频" in csv.text
    assert client.get('/api/bilibili/content/videos?q=简介').json()['total'] == 1
    assert client.get('/api/bilibili/content/comments?task_id=other').json()['total'] == 0


@pytest.mark.asyncio
async def test_limit_includes_replies_and_zero_disables_comments(bili):
    app, client = bili
    account(client)
    tid = task(client,max_comments=2)
    result = await run_task(app,client,tid)
    assert result['comments'] == 2 and FixtureClient.reply_pages == [1]
    FixtureClient.reply_pages.clear()
    tid = task(client,max_comments=0)
    result = await run_task(app,client,tid)
    assert result['comments'] == 0 and not FixtureClient.reply_pages


@pytest.mark.asyncio
async def test_second_task_has_independent_relations(bili):
    app,client=bili
    account(client)
    for _ in range(2):
        result=await run_task(app,client,task(client))
        assert result['comments']==3 and result['videos']==1
    assert client.get('/api/bilibili/overview').json()['comments']==3


@pytest.mark.asyncio
async def test_pause_saves_inflight_page_and_resume_completed_step(bili):
    app, client = bili
    account(client)
    tid = task(client,max_comments=0)
    w=app.state.bilibili.worker
    unthrottle(app);await w.tick() # discovery
    unthrottle(app);t,a,owner=w.claim()
    assert client.post(f'/api/bilibili/tasks/{tid}/pause').status_code==200
    result,state=await w.execute(t,a,w.directory/'pause.part')
    assert w.finish(t.id,a.id,owner,result,state)
    paused=client.get('/api/bilibili/tasks/'+tid).json()
    assert paused['status']=='paused' and paused['videos']==1
    assert client.post(f'/api/bilibili/tasks/{tid}/resume').json()['status']=='succeeded'


@pytest.mark.asyncio
async def test_expired_lease_cannot_save_and_account_mutex(bili):
    app,client=bili
    aid=account(client);tid=task(client)
    w=app.state.bilibili.worker
    unthrottle(app);t,a,owner=w.claim()
    assert client.post(f'/api/bilibili/accounts/{aid}/check').status_code==409
    assert client.patch(f'/api/bilibili/accounts/{aid}',json={'enabled':False}).status_code==409
    assert w.claim() is None
    result,state=await w.execute(t,a,w.directory/'stale.part')
    with app.state.factory.begin() as s:
        s.get(Task,tid).lease_until=0;s.get(Account,aid).lease_until=0
    assert not w.finish(tid,aid,owner,result,state)
    assert client.get('/api/bilibili/tasks/'+tid).json()['videos']==0


@pytest.mark.asyncio
async def test_risk_blocks_account_and_keeps_checkpoint(bili):
    app,client=bili
    aid=account(client);tid=task(client,kind='keyword',target='咖啡')
    FixtureClient.failure=BiliError('平台限制',state='blocked')
    unthrottle(app);await app.state.bilibili.worker.tick()
    assert client.get('/api/bilibili/accounts').json()[0]['state']=='blocked'
    assert client.get('/api/bilibili/tasks/'+tid).json()['status']=='waiting'
    FixtureClient.failure=None
    assert client.post(f'/api/bilibili/accounts/{aid}/check').json()['state']=='ready'
    result=await run_task(app,client,tid)
    assert result['status']=='succeeded' and result['videos']==2


@pytest.mark.asyncio
async def test_network_retry_budget(bili):
    app,client=bili
    account(client);tid=task(client,kind='keyword',target='测试')
    FixtureClient.failure=BiliError('网络暂时异常',retryable=True)
    for _ in range(3):
        unthrottle(app);await app.state.bilibili.worker.tick()
    assert client.get('/api/bilibili/tasks/'+tid).json()['status']=='failed'
    FixtureClient.failure=None
    assert client.post(f'/api/bilibili/tasks/{tid}/retry').status_code==200
    assert (await run_task(app,client,tid))['status']=='succeeded'


@pytest.mark.asyncio
async def test_saved_file_and_path_boundary(bili, tmp_path):
    app,client=bili
    account(client);tid=task(client,max_comments=0,download=True)
    assert (await run_task(app,client,tid))['status']=='succeeded'
    response=client.get(f'/api/bilibili/videos/{BV1}/file')
    assert response.status_code==200 and response.content[4:8]==b'ftyp'
    with app.state.factory.begin() as s:
        s.get(Video,BV1).media={'state':'saved','path':str(tmp_path/'outside.mp4')}
    assert client.get(f'/api/bilibili/videos/{BV1}/file').status_code==404


def test_qr_cancel_and_identity_switch(bili):
    app,client=bili
    aid=account(client)
    qr=client.post(f'/api/bilibili/accounts/{aid}/login').json()
    assert qr['qr'].startswith('data:image/svg+xml;base64,') and 'fixture-poll-key' not in str(qr)
    result=client.post(f"/api/bilibili/logins/{qr['id']}/cancel")
    assert result.json()['status']=='cancelled'
    with app.state.factory() as s:
        assert s.get(Account,aid).lease_until==0
    FixtureClient.identity='999'
    assert client.post(f'/api/bilibili/accounts/{aid}/check').json()['state']=='needs_login'


def test_qr_success(bili):
    app,client=bili
    aid=client.post('/api/bilibili/accounts',json={'name':'扫码账号'}).json()['id']
    FixtureClient.login_complete=True
    qr=client.post(f'/api/bilibili/accounts/{aid}/login').json()
    for _ in range(30):
        state=client.get(f"/api/bilibili/logins/{qr['id']}").json()
        if state['status']!='pending':break
        time.sleep(.01)
    assert state['status']=='succeeded'
    assert client.get('/api/bilibili/accounts').json()[0]['state']=='ready'


def test_access_and_csrf(bili, monkeypatch):
    _,client=bili
    assert client.post('/api/bilibili/accounts',json={'name':'账号'},headers={'Origin':'https://evil.example'}).status_code==403
    monkeypatch.setenv('CHANNELS_ADMIN_TOKEN','private-admin-token')
    assert client.get('/api/bilibili/accounts').status_code==401
    assert client.get('/api/bilibili/accounts',headers={'Authorization':'Bearer private-admin-token'}).status_code==200


@pytest.mark.asyncio
async def test_http_risk_redaction_and_scoped_redirect():
    async def risk(request):
        return httpx.Response(412,text='SESSDATA=private')
    async with Client(transport=httpx.MockTransport(risk)) as c:
        with pytest.raises(BiliError,match='限制') as e:
            await c.check()
        assert e.value.state=='blocked' and 'private' not in str(e.value)
    visited=[]
    async def redirect(request):
        visited.append(request.url.host)
        assert 'cookie' not in request.headers
        return httpx.Response(302,headers={'Location':'http://127.0.0.1/private'})
    async with Client(cookies(COOKIE),transport=httpx.MockTransport(redirect)) as c:
        with pytest.raises(ValueError):await c.resolve('https://b23.tv/abc')
    assert visited==['b23.tv']


@pytest.mark.asyncio
async def test_mp4_download_validation_and_no_cookie_leak(tmp_path):
    Client._keys=(time.time(),'a'*32,'b'*32)
    async def platform(request):
        return httpx.Response(200,json={'code':0,'data':{'durl':[{'url':'https://test.bilivideo.com/video.mp4'}]}})
    async def media(request):
        assert 'cookie' not in request.headers
        return httpx.Response(200,content=b'<html>login required</html>')
    async with Client(cookies(COOKIE),transport=httpx.MockTransport(platform),media_transport=httpx.MockTransport(media)) as c:
        path=tmp_path/'bad.part'
        with pytest.raises(BiliError,match='MP4'):await c.download(BV1,'456',path)
        assert not path.exists()


def test_wbi_reference_vector():
    # Published vector, also checked by upstream tests/unit/test_signing_wbi.py.
    result=sign({'foo':'114','bar':'514','zab':1919810},'7cd084941338484aae1ad9425b84077c','4932caff0ff746eab6f01bf08b70ac45',1702204169)
    assert result['w_rid']=='8f6f2b5b3d485fe1886cec6a0be8c5d4'


@pytest.mark.asyncio
async def test_wbi_wire_encoding_and_stale_guest_session():
    Client._keys=(time.time(),'a'*32,'b'*32)
    async def wire(request):
        assert b'keyword=a%20b%2Fc' in request.url.query
        return httpx.Response(200,json={'code':0,'data':{'result':[], 'numPages':0}})
    async with Client(transport=httpx.MockTransport(wire)) as c:
        await c.discover('keyword','a b/c',1)
    async def guest(request):
        return httpx.Response(200,json={'code':-101,'data':{'isLogin':False}})
    async with Client(cookies(COOKIE),transport=httpx.MockTransport(guest)) as c:
        with pytest.raises(BiliError) as e:await c.check()
        assert e.value.state=='needs_login'


@pytest.mark.asyncio
async def test_repeated_comment_cursor_is_partial(bili, monkeypatch):
    app,client=bili
    account(client);tid=task(client,max_comments=100,replies=False)
    async def repeat(self,aid,cursor):
        return {'replies':[raw_comment(100)], 'cursor':{'is_end':False,'pagination_reply':{'next_offset':'same'}}}
    monkeypatch.setattr(FixtureClient,'comments',repeat)
    result=await run_task(app,client,tid)
    assert result['status']=='partial' and result['comments']==1 and '重复' in result['reason']


@pytest.mark.asyncio
async def test_closed_comments_preserve_metadata(bili, monkeypatch):
    app,client=bili
    account(client);tid=task(client)
    async def closed(self,aid,cursor):raise BiliError('评论区不可见',state='comments_unavailable')
    monkeypatch.setattr(FixtureClient,'comments',closed)
    result=await run_task(app,client,tid)
    assert result['status']=='partial' and result['videos']==1 and result['comments']==0
