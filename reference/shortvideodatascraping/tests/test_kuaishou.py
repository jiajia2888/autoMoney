import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.kuaishou.browser import Browser, download_video
from app.kuaishou.data import KuaishouError, metric, normalize_comments, normalize_video, session_key, storage_state, target_url, video_id
from app.kuaishou.models import Account, Comment, Task, Video

COOKIE = "did=fixture-device; passToken=fixture-private-session"
V1, V2 = "3xabc123", "3xdef456"
BIG_ID = 9876543210987654321


class BrowserFixture:
    failure = None

    def __init__(self, state=None, *, headless=True):
        self.state = state or storage_state(COOKIE)
        self.context = self
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def storage_state(self):
        return self.state

    async def guard(self):
        pass

    def login_alive(self):
        return not self.closed

    async def identity(self):
        return {"user_id": "test-kuaishou-user", "nickname": "测试账号"}

    async def check(self):
        return {"identity": await self.identity(), "storage": self.state}

    async def open_login(self):
        return "请在浏览器中登录快手"

    async def qr(self):
        return b"fixture-png"

    async def discover(self, task):
        if self.failure:
            raise self.failure
        return {"queue": [{"id": i, "url": "https://www.kuaishou.com/short-video/" + i} for i in (V1, V2)], "complete": True, "reason": "达到作品数量上限"}

    async def detail(self, url, task, destination):
        if self.failure:
            raise self.failure
        identity = video_id(url)
        return {"video": {"photo": {"id": identity, "caption": "=测试文案", "realLikeCount": "1.2万", "viewCount": 12345, "commentCount": 2}, "author": {"id": "creator", "name": "作者"}},
                "comments": normalize_comments([{"comment_id": BIG_ID, "content": "评论", "subComments": [{"comment_id": BIG_ID + 1, "content": "回复"}]}], task.max_comments, task.replies),
                "complete": True, "reason": "评论列表结束", "media": {}}


@pytest.fixture
def ks(tmp_path):
    BrowserFixture.failure = None
    app = create_app(data_dir=tmp_path, start_worker=False, kuaishou_browser_factory=BrowserFixture)
    with TestClient(app, headers={"X-Requested-With": "channels-console"}) as client:
        yield app, client
    BrowserFixture.failure = None


def ready_account(app, client):
    response = client.post("/api/kuaishou/accounts", json={"name": "快手测试账号", "cookies": COOKIE, "interval": 3})
    assert response.status_code == 201, response.text
    identity = response.json()["id"]
    assert client.post(f"/api/kuaishou/accounts/{identity}/check").json()["state"] == "ready"
    unthrottle(app)
    return identity


def unthrottle(app):
    with app.state.factory.begin() as session:
        for item in session.scalars(select(Account)):
            item.next_at = 0


def new_task(client, **extra):
    response = client.post("/api/kuaishou/tasks", json={"kind": "keyword", "target": "咖啡", "max_videos": 2, "max_comments": 2, **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_encrypted_credentials_and_duplicate_sessions(ks):
    app, client = ks
    identity = ready_account(app, client)
    assert "fixture-private" not in client.get("/api/kuaishou/accounts").text
    with app.state.factory() as session:
        item = session.get(Account, identity)
        assert "fixture-private" not in item.secret
        assert app.state.kuaishou.worker.decode(item)["cookies"][1]["value"] == "fixture-private-session"
    assert client.post("/api/kuaishou/accounts", json={"name": "重复", "cookies": COOKIE}).status_code == 409


@pytest.mark.parametrize("value", ["did=secret", '{"cookies":"secret"}', '[{"name":"passToken","value":42}]', "passToken="])
def test_rejected_cookie_never_echoes_input(ks, value):
    _, client = ks
    response = client.post("/api/kuaishou/accounts", json={"name": "测试", "cookies": value})
    assert response.status_code == 422
    assert value not in response.text


def test_cookie_domain_and_expiry():
    state = storage_state({"cookies": [{"name": "passToken", "value": "real"}, {"name": "other", "value": "no", "domain": ".example.com"}], "origins": [{"origin": "https://other.test", "localStorage": []}]})
    assert len(state["cookies"]) == 1 and state["origins"] == []
    assert session_key(state) == session_key(storage_state("passToken=real"))
    with pytest.raises(ValueError):
        storage_state([{"name": "passToken", "value": "expired", "expires": 1}])
    assert storage_state("kuaishou.server.web_st=valid")["cookies"]


@pytest.mark.parametrize("url", ["https://www.kuaishou.com.evil.test/short-video/abc", "https://localhost/short-video/abc", "https://u:p@www.kuaishou.com/short-video/abc", "https://www.kuaishou.com:8443/short-video/abc", "https://www.kuaishou.com/profile/test", "https://v.kuaishou.com/a/b/c", "https://www.kuaishou.com/short-video/.."])
def test_target_rejects_unexpected_navigation(url):
    with pytest.raises(ValueError):
        target_url(url)


def test_share_and_creator_urls():
    assert target_url("复制打开快手 https://v.kuaishou.com/abc_123/ 看作品") == "https://v.kuaishou.com/abc_123/"
    assert target_url("https://www.kuaishou.com/profile/user1", "creator").endswith("/profile/user1")
    assert video_id("https://v.kuaishou.com/share-token") == ""
    assert video_id("https://www.kuaishou.com/short-video/3abc") == "3abc"
    assert video_id("https://www.kuaishou.com/fw/photo?photoId=3abc") == "3abc"


def test_platform_fields_and_reply_precision():
    video = normalize_video({"photo": {"id": V1, "caption": "完整文案", "realLikeCount": "1.2万", "viewCount": 0}, "author": {"id": "u", "name": "名字"}})
    assert video["likes"] is None and video["view_count"] == 0 and video["author"] == "名字"
    assert metric(True) is None and metric("1,234") == 1234
    raw = [{"comment_id": BIG_ID, "content": "一级", "subCommentsV2": [{"comment_id": BIG_ID + 1, "content": "回复"}]}]
    values = normalize_comments(raw + raw, 2, True)
    assert [c["id"] for c in values] == [str(BIG_ID), str(BIG_ID + 1)]
    assert values[1]["root_id"] == str(BIG_ID) == values[1]["parent_id"]
    assert len(normalize_comments(raw, 10, False)) == 1


@pytest.mark.asyncio
async def test_end_to_end_flow_and_csv(ks):
    app, client = ks
    ready_account(app, client)
    task_id = new_task(client)
    for _ in range(3):
        assert await app.state.kuaishou.worker.tick()
        unthrottle(app)
    result = client.get("/api/kuaishou/tasks/" + task_id).json()
    assert result["status"] == "succeeded" and result["videos"] == 2 and result["comments"] == 4
    videos = client.get("/api/kuaishou/content/videos?task_id=" + task_id).json()
    assert videos["total"] == 2 and videos["items"][0]["view_count"] == 12345
    assert client.get("/api/kuaishou/content/comments?video_id=" + V1).json()["total"] == 2
    csv = client.get("/api/kuaishou/export/videos").content.decode("utf-8-sig")
    assert "'=测试文案" in csv and "view_count" in csv
    assert client.get("/api/xhs/content/notes").json()["total"] == 0
    assert client.get("/api/douyin/content/videos").json()["total"] == 0


@pytest.mark.asyncio
async def test_zero_comments_and_pause_resume(ks):
    app, client = ks
    ready_account(app, client)
    task_id = new_task(client, kind="url", target="https://www.kuaishou.com/short-video/" + V1, max_comments=0)
    worker = app.state.kuaishou.worker
    assert await worker.tick()
    unthrottle(app)
    task, account, owner = worker.claim()
    assert client.post(f"/api/kuaishou/tasks/{task_id}/pause").status_code == 200
    result, state = await worker.execute(task, account, app.state.kuaishou.directory / "test.part")
    assert worker.finish(task.id, account.id, owner, result, state)
    assert client.get("/api/kuaishou/tasks/" + task_id).json()["status"] == "paused"
    assert client.post(f"/api/kuaishou/tasks/{task_id}/resume").status_code == 200
    # Finishing the final video while paused must resume without indexing an empty queue.
    unthrottle(app)
    assert await worker.tick()
    final = client.get("/api/kuaishou/tasks/" + task_id).json()
    assert final["status"] == "succeeded" and final["comments"] == 0


def test_leases_and_stale_result_fence(ks):
    app, client = ks
    identity = ready_account(app, client)
    new_task(client)
    new_task(client)
    worker = app.state.kuaishou.worker
    task, account, owner = worker.claim()
    assert not worker.claim()
    assert client.patch("/api/kuaishou/accounts/" + identity, json={"enabled": False}).status_code == 409
    with app.state.factory.begin() as session:
        session.get(Task, task.id).owner = "new-owner"
    assert worker.finish(task.id, account.id, owner, {"discovery": {"queue": [], "complete": True, "reason": "stale"}}, storage_state(COOKIE)) is False


@pytest.mark.asyncio
async def test_verification_halts_account_and_partial_results(ks):
    app, client = ks
    identity = ready_account(app, client)
    task_id = new_task(client)
    BrowserFixture.failure = KuaishouError("需要验证", state="verification")
    await app.state.kuaishou.worker.tick()
    assert client.get("/api/kuaishou/accounts").json()[0]["state"] == "verification"
    assert client.get("/api/kuaishou/tasks/" + task_id).json()["status"] == "waiting"
    assert not app.state.kuaishou.worker.claim()


def test_auth_csrf_and_login_lifecycle(ks, monkeypatch):
    app, client = ks
    identity = ready_account(app, client)
    attempt = client.post(f"/api/kuaishou/accounts/{identity}/browser-login").json()
    for _ in range(50):
        result = client.get("/api/kuaishou/logins/" + attempt["id"]).json()
        if result["status"] == "succeeded":
            break
        time.sleep(.05)
    # Confirm wakes the poller without waiting for its two second interval.
    if result["status"] == "pending":
        client.post(f"/api/kuaishou/logins/{attempt['id']}/confirm")
        for _ in range(40):
            result = client.get("/api/kuaishou/logins/" + attempt["id"]).json()
            if result["status"] != "pending":
                break
            time.sleep(.05)
    assert result["status"] == "succeeded"
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "fixture-admin-token")
    assert client.get("/api/kuaishou/overview").status_code == 401
    headers = {"Authorization": "Bearer fixture-admin-token"}
    assert client.get("/api/kuaishou/overview", headers=headers).status_code == 200
    assert client.post("/api/kuaishou/accounts", json={"name": "bad"}, headers={**headers, "Origin": "https://other.test"}).status_code == 403


def test_graphql_and_rest_capture_pagination():
    browser = Browser()
    browser.ingest({"data": {"visionSearchPhoto": {"result": 1, "feeds": [{"photo": {"id": V1}}], "pcursor": "next"}}})
    browser.ingest({"data": {"visionSearchPhoto": {"result": 1, "feeds": [{"photo": {"id": V1}}, {"photo": {"id": V2}}], "pcursor": "no_more"}}})
    queue, ended, valid = browser.listing("visionSearchPhoto")
    assert len(queue) == 2 and ended and valid
    browser.ingest({"result": 1, "rootCommentsV2": [{"comment_id": BIG_ID, "hasSubComments": True}], "pcursorV2": "no_more"}, {"photoId": V1})
    values, complete = browser.comment_snapshot(V1, 10, True)
    assert len(values) == 1 and not complete
    browser.ingest({"result": 1, "subCommentsV2": [{"comment_id": BIG_ID + 1, "content": "回复"}], "pcursorV2": "no_more"}, {"photoId": V1, "rootCommentId": BIG_ID})
    values, complete = browser.comment_snapshot(V1, 10, True)
    assert complete and values[1]["root_id"] == str(BIG_ID)
    assert browser.comment_snapshot(V2, 10, True) == ([], False)


@pytest.mark.asyncio
async def test_live_rejection_is_explicit():
    browser = Browser()
    browser.page = SimpleNamespace(url="https://www.kuaishou.com/new-reco", locator=lambda _: SimpleNamespace(inner_text=AsyncMock(return_value='{"result":2,"request_id":"private"}')))
    with pytest.raises(KuaishouError, match="result: 2") as exc:
        await browser.guard()
    assert exc.value.state == "verification" and "private" not in str(exc.value)


@pytest.mark.asyncio
async def test_qr_callback_waits_for_matching_web_cookie_and_preserves_platform_identity():
    browser = Browser()
    browser.page = SimpleNamespace(url="https://passport.kuaishou.com/pc/account/login")
    value = {"result": 1, "userId": BIG_ID, "kuaishou.server.web_st": "confirmed-web-token"}
    response = SimpleNamespace(json=AsyncMock(return_value=value), request=SimpleNamespace(post_data="sid=kuaishou.server.web"))
    await browser.capture_login(response, "/rest/c/infra/ks/qr/scanResult")
    assert browser.scan_phase == "scanned" and "手机" in browser.login_message()
    await browser.capture_login(response, "/rest/c/infra/ks/qr/acceptResult")
    assert browser.scan_phase == "confirmed"
    await browser.capture_login(response, "/pass/kuaishou/login/qr/callback")
    assert browser.scan_phase == "syncing"
    browser.goto = AsyncMock(side_effect=AssertionError("must not interrupt the official STS redirect"))
    browser.context = SimpleNamespace(storage_state=AsyncMock(return_value=storage_state("kuaishou.server.web_st=other-token")))
    with pytest.raises(KuaishouError, match="同步"):
        await browser.identity()
    browser.context.storage_state.return_value = storage_state("kuaishou.server.web_st=confirmed-web-token")
    assert (await browser.identity())["user_id"] == str(BIG_ID)
    assert not browser.goto.called


@pytest.mark.asyncio
async def test_passport_default_service_cannot_be_mistaken_for_web_login():
    browser = Browser()
    response = SimpleNamespace(json=AsyncMock(return_value={"result": 1, "sid": "kuaishou.web.api", "userId": BIG_ID, "kuaishou.web.api_st": "wrong-service"}), request=SimpleNamespace(post_data="sid=kuaishou.web.api"))
    await browser.capture_login(response, "/pass/kuaishou/login/qr/callback")
    assert browser.scan_identity is None
    with pytest.raises(KuaishouError, match="不属于网页版"):
        await browser.guard()


def test_passport_url_has_an_explicit_allowlisted_sts_callback():
    from app.kuaishou.browser import login_url
    from urllib.parse import parse_qs, urlsplit
    q = parse_qs(urlsplit(login_url()).query)
    assert q['sid'] == ['kuaishou.server.web']
    assert q['callback'] == ['https://www.kuaishou.com/rest/infra/sts']
    assert q['redirectURL'] == ['https://www.kuaishou.com/new-reco']


@pytest.mark.asyncio
async def test_illegal_passport_redirect_is_reported_instead_of_waiting_forever():
    browser = Browser()
    browser.page = SimpleNamespace(url='https://passport.kuaishou.com/pc/account/login', locator=lambda _: SimpleNamespace(inner_text=AsyncMock(return_value='跳转地址不合法 为保障账号安全，已停止访问该链接。')))
    with pytest.raises(KuaishouError, match='回跳地址') as exc:
        await browser.guard()
    assert exc.value.state == 'verification'


@pytest.mark.asyncio
async def test_download_validates_address_and_mp4(tmp_path, monkeypatch):
    assert (await download_video("http://127.0.0.1/private", tmp_path / "bad.part"))["state"] == "failed"
    import httpx
    original = httpx.AsyncClient
    async def handler(request):
        return httpx.Response(200, content=b'\x00\x00\x00\x18ftypisom' + b'0' * 100)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    path = tmp_path / "valid.part"
    result = await download_video("https://video.kwaicdn.com/test.mp4", path)
    assert result["state"] == "saved" and result["bytes"] == 112 and len(result["sha256"]) == 64
