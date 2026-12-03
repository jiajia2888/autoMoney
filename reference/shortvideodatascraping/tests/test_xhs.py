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
from app.xhs.data import XhsError, metric, normalize_comments, storage_state, target_url
from app.xhs.browser import Browser, STATE, download_video
from app.xhs.models import Account, Comment, Note, Task, TaskComment, TaskNote

NOTE1, NOTE2 = "a" * 24, "b" * 24
COOKIE = "a1=fixture-device; web_session=fixture-private-session"


class BrowserFixture:
    failure = None

    def __init__(self, state=None, *, headless=True):
        self.state = state or storage_state(COOKIE)
        self.context = self
        self.headless = headless
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def guard(self):
        pass

    def login_alive(self):
        return not self.closed

    async def open_login(self):
        return "请在打开的浏览器中完成登录"

    async def storage_state(self):
        return self.state

    async def identity(self):
        return {"user_id": "test-xhs-user", "nickname": "测试采集账号"}

    async def check(self):
        return {"identity": await self.identity(), "storage": self.state}

    async def qr(self):
        return b"fixture-qr-png"

    async def discover(self, task):
        if self.failure:
            raise self.failure
        return {"queue": [{"id": n, "url": f"https://www.xiaohongshu.com/explore/{n}?xsec_token=fixture-token"} for n in (NOTE1, NOTE2)], "complete": False, "reason": "列表未确认末页"}

    async def detail(self, url, task, destination):
        if self.failure:
            raise self.failure
        identity = url.split("?", 1)[0].rsplit("/", 1)[-1]
        return {"note": {"noteId": identity, "type": "video", "title": "=危险公式", "desc": "测试正文", "user": {"userId": "creator", "nickname": "作者"}, "interactInfo": {"likedCount": "1.2万", "commentCount": "20"}},
                "comments": normalize_comments([{"id": "c1", "content": "一级评论", "subComments": [{"id": "r1", "content": "回复"}]}], task.max_comments, task.replies),
                "complete": True, "reason": "达到评论上限", "media": {}}


@pytest.fixture
def xhs(tmp_path):
    BrowserFixture.failure = None
    app = create_app(db_url=f"sqlite:///{tmp_path / 'xhs-test.db'}", data_dir=tmp_path, start_worker=False, xhs_browser_factory=BrowserFixture)
    with TestClient(app, headers={"X-Requested-With": "channels-console"}) as client:
        yield app, client
    BrowserFixture.failure = None


def account(client, name="账号"):
    response = client.post("/api/xhs/accounts", json={"name": name, "cookies": COOKIE, "interval": 3})
    assert response.status_code == 201, response.text
    identity = response.json()["id"]
    assert client.post(f"/api/xhs/accounts/{identity}/check").json()["state"] == "ready"
    unthrottle(client.app)
    return identity


def task(client, **extra):
    response = client.post("/api/xhs/tasks", json={"kind": "keyword", "target": "咖啡", "max_notes": 2, "max_comments": 2, **extra})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def unthrottle(app):
    with app.state.factory.begin() as session:
        for item in session.scalars(select(Account)).all():
            item.next_at = 0


def test_credentials_encrypted_and_deduplicated(xhs):
    app, client = xhs
    identity = account(client)
    public = client.get("/api/xhs/accounts").text
    assert "fixture-private-session" not in public and "fixture-device" not in public
    with app.state.factory() as session:
        item = session.get(Account, identity)
        assert "fixture-private-session" not in item.secret
        assert app.state.xhs.worker.decode(item)["cookies"][1]["value"] == "fixture-private-session"
    assert client.post("/api/xhs/accounts", json={"name": "重复", "cookies": COOKIE}).status_code == 409


@pytest.mark.parametrize("value", ["wrong", "[]", '{"cookies": "private"}', '[{"name":"web_session","value":123}]', "web_session=; other=private",
                                  '[{"name":"web_session","value":"private","domain":123}]',
                                  '[{"name":"web_session","value":"private","expires":"NaN"}]'])
def test_bad_cookies_do_not_echo_input(xhs, value):
    _, client = xhs
    response = client.post("/api/xhs/accounts", json={"name": "账号", "cookies": value})
    assert response.status_code == 422
    assert "private" not in response.text


def test_cookie_formats_and_scope():
    for value in [COOKIE, [{"name": "web_session", "value": "session"}], {"cookies": [{"name": "web_session", "value": "session", "domain": ".xiaohongshu.com"}]}]:
        assert storage_state(value)["cookies"]
    with pytest.raises(ValueError):
        storage_state([{"name": "web_session", "value": "session", "domain": ".evil.example"}])


@pytest.mark.parametrize("url", ["http://localhost/test", "https://www.xiaohongshu.com.evil.example/explore/" + NOTE1,
                                  "https://www.xiaohongshu.com:443/explore/" + NOTE1, "https://user@www.xiaohongshu.com/explore/" + NOTE1,
                                  "https://www.xiaohongshu.com/explore/not-a-note", "https://www.xiaohongshu.com/user/profile/" + NOTE1])
def test_target_url_rejects_invalid_urls(url):
    with pytest.raises(ValueError):
        target_url(url)


def test_share_text_and_token_preserved():
    url = "https://www.xiaohongshu.com/explore/" + NOTE1 + "?xsec_token=abc%2B123&xsec_source=pc_share"
    assert target_url("分享一下 " + url + " 复制打开") == url
    assert target_url("http://xhslink.com/a/123456") == "https://xhslink.com/a/123456"


def test_counts_do_not_invent_precision():
    assert metric("1.2万") is None
    assert metric("1,234") == 1234
    assert metric(None) is None
    assert metric(0) == 0
    assert metric(True) is None


def test_replies_limit_and_dedup():
    items = [{"id": "c1", "subComments": [{"id": "r1"}, {"id": "r1"}, {"id": "r2"}]}]
    result = normalize_comments(items, 2, True)
    assert [c["id"] for c in result] == ["c1", "r1"]
    assert result[1]["root_id"] == result[1]["parent_id"] == "c1"
    assert len(normalize_comments(items, 100, False)) == 1


@pytest.mark.asyncio
async def test_complete_flow_and_csv(xhs):
    app, client = xhs
    identity = account(client)
    tid = task(client, account_id=identity)
    worker = app.state.xhs.worker
    for _ in range(3):
        unthrottle(app)
        assert await worker.tick()
    result = client.get(f"/api/xhs/tasks/{tid}").json()
    assert result["status"] == "partial"  # list exhaustion was never confirmed
    assert (result["notes"], result["comments"], result["remaining"]) == (2, 4, 0)
    assert "xsec_token" not in json.dumps(result)
    notes = client.get("/api/xhs/content/notes", params={"task_id": tid}).json()
    assert notes["total"] == 2 and notes["items"][0]["likes"] is None
    comments = client.get("/api/xhs/content/comments", params={"task_id": tid, "note_id": NOTE1}).json()
    assert comments["total"] == 2
    exported = client.get("/api/xhs/export/notes", params={"task_id": tid})
    assert exported.text.startswith("\ufeff") and "'=危险公式" in exported.text
    assert "fixture-private-session" not in exported.text


@pytest.mark.asyncio
async def test_url_task_and_zero_comments(xhs):
    app, client = xhs
    account(client)
    tid = task(client, kind="url", target=f"https://www.xiaohongshu.com/explore/{NOTE1}", max_comments=0)
    assert await app.state.xhs.worker.tick()
    unthrottle(app)
    assert await app.state.xhs.worker.tick()
    result = client.get(f"/api/xhs/tasks/{tid}").json()
    assert (result["status"], result["notes"], result["comments"], result["max_notes"]) == ("succeeded", 1, 0, 1)


@pytest.mark.asyncio
async def test_pause_inflight_saves_then_resume(xhs):
    app, client = xhs
    account(client)
    tid = task(client)
    worker = app.state.xhs.worker
    claimed, a, owner = worker.claim()
    assert client.post(f"/api/xhs/tasks/{tid}/pause").status_code == 200
    result, state = await worker.execute(claimed, a, Path("unused.part"))
    worker.finish(tid, a.id, owner, result, state)
    assert client.get(f"/api/xhs/tasks/{tid}").json()["status"] == "paused"
    assert worker.claim() is None
    client.post(f"/api/xhs/tasks/{tid}/resume")
    unthrottle(app)
    assert await worker.tick()
    assert client.get(f"/api/xhs/tasks/{tid}").json()["notes"] == 1


def test_account_exclusivity_and_expired_reply_fence(xhs):
    app, client = xhs
    aid = account(client)
    task(client)
    task(client)
    worker = app.state.xhs.worker
    first, a, owner = worker.claim()
    assert worker.claim() is None
    assert client.patch(f"/api/xhs/accounts/{aid}", json={"enabled": False}).status_code == 409
    assert client.post(f"/api/xhs/accounts/{aid}/check").status_code == 409
    with app.state.factory.begin() as session:
        session.get(Task, first.id).lease_until = 0
        session.get(Account, aid).lease_until = 0
    assert worker.claim() is not None
    assert worker.finish(first.id, aid, owner, {"discovery": {"queue": [], "complete": True, "reason": "stale"}}, storage_state(COOKIE)) is False
    with app.state.factory() as session:
        assert session.get(Task, first.id).checkpoint == {}


@pytest.mark.asyncio
async def test_login_failure_stops_scheduling(xhs):
    app, client = xhs
    aid = account(client)
    tid = task(client)
    BrowserFixture.failure = XhsError("请重新登录", state="needs_login")
    assert await app.state.xhs.worker.tick()
    assert client.get("/api/xhs/accounts").json()[0]["state"] == "needs_login"
    unthrottle(app)
    assert app.state.xhs.worker.claim() is None
    assert client.get(f"/api/xhs/tasks/{tid}").json()["status"] == "waiting"
    BrowserFixture.failure = None
    client.post(f"/api/xhs/accounts/{aid}/check")
    unthrottle(app)
    with app.state.factory.begin() as session:
        session.get(Task, tid).available_at = 0
    assert await app.state.xhs.worker.tick()


def test_fatal_failure_can_retry(xhs):
    app, client = xhs
    aid = account(client)
    tid = task(client)
    worker = app.state.xhs.worker
    _, _, owner = worker.claim()
    worker.fail(tid, aid, owner, XhsError("页面结构变化"))
    assert client.get(f"/api/xhs/tasks/{tid}").json()["status"] == "failed"
    assert client.post(f"/api/xhs/tasks/{tid}/retry").json()["status"] == "queued"


def test_media_path_is_contained(xhs, tmp_path):
    app, client = xhs
    with app.state.factory.begin() as session:
        session.add(Note(id=NOTE1, type="video", source_url="https://www.xiaohongshu.com/explore/" + NOTE1, collected_at=time.time(), media={"state": "saved", "path": str(tmp_path / "outside.mp4")}))
    (tmp_path / "outside.mp4").write_bytes(b"private")
    assert client.get(f"/api/xhs/notes/{NOTE1}/file").status_code == 404


def test_auth_and_cross_site_protection(xhs, monkeypatch):
    _, client = xhs
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "admin-private-token")
    assert client.get("/api/xhs/overview").status_code == 401
    response = client.get("/api/xhs/overview", headers={"Authorization": "Bearer admin-private-token"})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert client.post("/api/xhs/accounts", json={"name": "bad"}, headers={"Authorization": "Bearer admin-private-token", "Origin": "https://evil.example"}).status_code == 403


def test_account_identity_cannot_change(xhs):
    app, client = xhs
    aid = account(client)
    _, owner = app.state.xhs.lease(aid)
    with pytest.raises(XhsError, match="原账号不同"):
        app.state.xhs.save_session(aid, owner, result={"identity": {"user_id": "another", "nickname": "other"}, "storage": storage_state(COOKIE)})


def test_same_user_cannot_be_imported_twice(xhs):
    _, client = xhs
    account(client)
    second = client.post("/api/xhs/accounts", json={"name": "同号新会话", "cookies": "web_session=different-session"}).json()
    checked = client.post(f"/api/xhs/accounts/{second['id']}/check")
    assert checked.json()["state"] == "duplicate"


def test_qr_login_lifecycle_and_shutdown(xhs):
    app, client = xhs
    aid = client.post("/api/xhs/accounts", json={"name": "扫码账号"}).json()["id"]
    result = client.post(f"/api/xhs/accounts/{aid}/login")
    assert result.status_code == 200 and result.json()["qr"].startswith("data:image/png;base64,")
    lid = result.json()["id"]
    assert client.post(f"/api/xhs/accounts/{aid}/login").status_code == 409
    for _ in range(30):
        status = client.get(f"/api/xhs/logins/{lid}").json()
        if status["status"] != "pending":
            break
        time.sleep(.1)
    assert status["status"] == "succeeded"
    assert "storage" not in status
    assert client.get("/api/xhs/accounts").json()[0]["has_session"]


class AssistedFixture(BrowserFixture):
    instances = []

    def __init__(self, state=None, *, headless=True):
        super().__init__(state, headless=headless)
        self.complete = False
        self.challenge = False
        self.check_calls = 0
        self.instances.append(self)

    async def identity(self):
        if not self.complete:
            raise XhsError("尚未登录", state="needs_login")
        return await super().identity()

    async def guard(self):
        if self.challenge:
            raise XhsError("请完成人工验证", state="verification")

    async def check(self):
        self.check_calls += 1
        await self.guard()
        return await super().check()


def assisted_login(app, client, aid=None):
    AssistedFixture.instances.clear()
    app.state.xhs.worker.browser_factory = AssistedFixture
    aid = aid or client.post("/api/xhs/accounts", json={"name": "人工辅助登录账号"}).json()["id"]
    response = client.post(f"/api/xhs/accounts/{aid}/browser-login")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["mode"] == "browser" and "qr" not in result and "browser" not in result
    assert result["expires_at"] > time.time() + 590
    browser = AssistedFixture.instances[-1]
    # This legacy in-memory fixture still exercises lease/cancel/save behavior;
    # even the legacy server endpoint must not create an interactive browser.
    assert browser.headless is True
    return aid, result["id"], browser


def wait_login(client, lid, status):
    for _ in range(35):
        result = client.get(f"/api/xhs/logins/{lid}").json()
        if result["status"] == status:
            return result
        time.sleep(.1)
    pytest.fail(f"Login did not reach {status}: {result['status']}")


def test_assisted_login_captures_and_encrypts_storage(xhs):
    app, client = xhs
    aid, lid, browser = assisted_login(app, client)
    browser.state["origins"] = [{"origin": "https://www.xiaohongshu.com", "localStorage": [{"name": "session-info", "value": "private-browser-storage"}]}]
    browser.complete = True
    client.post(f"/api/xhs/logins/{lid}/confirm")
    result = wait_login(client, lid, "succeeded")
    assert "private-browser-storage" not in json.dumps(result)
    assert browser.check_calls == 1
    with app.state.factory() as session:
        saved = session.get(Account, aid)
        assert saved.state == "ready" and "private-browser-storage" not in saved.secret
        assert app.state.xhs.worker.decode(saved)["origins"][0]["localStorage"][0]["value"] == "private-browser-storage"
    assert browser.closed


def test_assisted_login_waits_for_human_verification(xhs):
    app, client = xhs
    aid, lid, browser = assisted_login(app, client)
    browser.challenge = True
    client.post(f"/api/xhs/logins/{lid}/confirm")
    for _ in range(20):
        pending = client.get(f"/api/xhs/logins/{lid}").json()
        if "人工验证" in pending["message"]:
            break
        time.sleep(.1)
    assert pending["status"] == "pending" and "人工验证" in pending["message"]
    assert not browser.closed
    assert client.get("/api/xhs/accounts").json()[0]["has_session"] is False
    browser.challenge, browser.complete = False, True
    client.post(f"/api/xhs/logins/{lid}/confirm")
    wait_login(client, lid, "succeeded")


def test_cancel_assisted_login_preserves_prior_session(xhs):
    app, client = xhs
    aid = account(client)
    with app.state.factory() as session:
        original = session.get(Account, aid).secret
    _, lid, browser = assisted_login(app, client, aid)
    assert client.post(f"/api/xhs/accounts/{aid}/check").status_code == 409
    result = client.post(f"/api/xhs/logins/{lid}/cancel")
    assert result.json()["status"] == "cancelled" and browser.closed
    with app.state.factory() as session:
        saved = session.get(Account, aid)
        assert saved.secret == original and saved.state == "ready" and saved.owner == "" and saved.lease_until == 0


def test_closing_assisted_browser_releases_account(xhs):
    app, client = xhs
    aid, lid, browser = assisted_login(app, client)
    browser.closed = True
    client.post(f"/api/xhs/logins/{lid}/confirm")
    result = wait_login(client, lid, "failed")
    assert "已关闭" in result["message"]
    with app.state.factory() as session:
        saved = session.get(Account, aid)
        assert not saved.secret and saved.owner == ""


def test_guest_cookie_cannot_be_saved_as_login(xhs):
    app, client = xhs
    _, lid, browser = assisted_login(app, client)
    browser.complete = True
    browser.state = {"cookies": [{"name": "a1", "value": "guest-only"}], "origins": []}
    client.post(f"/api/xhs/logins/{lid}/confirm")
    for _ in range(20):
        if browser.check_calls:
            break
        time.sleep(.1)
    assert client.get(f"/api/xhs/logins/{lid}").json()["status"] == "pending"
    assert client.get("/api/xhs/accounts").json()[0]["has_session"] is False
    assert client.post(f"/api/xhs/logins/{lid}/cancel").json()["status"] == "cancelled"


def test_expired_login_does_not_report_success(xhs):
    app, client = xhs
    aid, lid, browser = assisted_login(app, client)
    with app.state.factory.begin() as session:
        session.get(Account, aid).lease_until = 0
    browser.complete = True
    client.post(f"/api/xhs/logins/{lid}/confirm")
    result = wait_login(client, lid, "failed")
    assert "替代" in result["message"]
    assert client.get("/api/xhs/accounts").json()[0]["has_session"] is False


def test_assisted_login_timeout_closes_window(xhs):
    app, client = xhs
    aid, lid, browser = assisted_login(app, client)
    app.state.xhs.logins[lid]["expires_at"] = time.time() - 1
    client.post(f"/api/xhs/logins/{lid}/confirm")
    result = wait_login(client, lid, "failed")
    assert "超时" in result["message"] and browser.closed
    with app.state.factory() as session:
        assert session.get(Account, aid).owner == ""


@pytest.mark.asyncio
async def test_retry_budget_and_account_pin(xhs):
    app, client = xhs
    aid = account(client)
    tid = task(client)
    worker = app.state.xhs.worker
    BrowserFixture.failure = XhsError("临时网络异常", retryable=True)
    for _ in range(3):
        unthrottle(app)
        with app.state.factory.begin() as session:
            session.get(Task, tid).available_at = 0
        assert await worker.tick()
    result = client.get(f"/api/xhs/tasks/{tid}").json()
    assert result["status"] == "failed" and result["account_id"] == aid


@pytest.mark.asyncio
async def test_platform_network_risk_is_explicit():
    class Locator:
        async def inner_text(self):
            return "安全限制\n当前网络存在风险，请切换可靠网络后重试\n300012"
    browser = Browser()
    browser.page = SimpleNamespace(url="https://www.xiaohongshu.com/website-login/notify", locator=lambda _: Locator())
    with pytest.raises(XhsError, match="300012") as result:
        await browser.guard()
    assert result.value.state == "verification"


@pytest.mark.asyncio
async def test_video_download_rejects_untrusted_address(tmp_path):
    result = await download_video("https://localhost/private.mp4", tmp_path / "video.part")
    assert result["state"] == "failed" and not (tmp_path / "video.part").exists()


@pytest.mark.asyncio
async def test_video_download_validates_mp4_and_hash(tmp_path, monkeypatch):
    import hashlib
    import httpx
    real_client = httpx.AsyncClient
    content = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 50
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content))
    monkeypatch.setattr("app.xhs.browser.httpx.AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs))
    result = await download_video("https://sns-video.xhscdn.com/fixture.mp4", tmp_path / "video.part")
    assert result["state"] == "saved" and result["sha256"] == hashlib.sha256(content).hexdigest()
    assert Path(result["path"]).read_bytes() == content


@pytest.mark.asyncio
async def test_invalid_video_is_removed(tmp_path, monkeypatch):
    import httpx
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"<html>not a video</html>"))
    monkeypatch.setattr("app.xhs.browser.httpx.AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs))
    path = tmp_path / "video.part"
    assert (await download_video("https://sns-video.xhscdn.com/fixture.mp4", path))["state"] == "failed"
    assert not path.exists()


class ListingPage:
    def __init__(self, snapshots):
        self.snapshots = iter(snapshots)
        self.reads = self.scrolls = 0

    async def evaluate(self, script):
        if script == STATE:
            self.reads += 1
            return next(self.snapshots)
        self.scrolls += 1


def listing_browser(snapshots, monkeypatch):
    browser = Browser()
    browser.page = ListingPage(snapshots)
    browser.goto = AsyncMock()
    browser.guard = AsyncMock()
    monkeypatch.setattr("app.xhs.browser.asyncio.sleep", AsyncMock())
    return browser


@pytest.mark.asyncio
async def test_discover_waits_for_first_result_without_exhausting_scrolls(monkeypatch):
    # The site initially publishes an empty ref before search finishes. Even an
    # initial hasMore=false value is not evidence that an asynchronous search ended.
    empty = {"search": [], "searchHasMore": False}
    loaded = {"search": [{"id": NOTE1, "noteCard": {"type": "video"}, "xsecToken": "fixture-access-token"}], "searchHasMore": True}
    browser = listing_browser([empty] * 6 + [loaded], monkeypatch)
    result = await browser.discover(SimpleNamespace(kind="keyword", target="外贸", max_notes=1))
    assert len(result["queue"]) == 1 and result["complete"]
    assert browser.page.reads == 7 and browser.page.scrolls == 0


@pytest.mark.asyncio
async def test_discover_timeout_is_retryable(monkeypatch):
    monkeypatch.setattr("app.xhs.browser.LISTING_WAIT_SECONDS", 0)
    browser = listing_browser([{"search": [], "searchHasMore": True}], monkeypatch)
    with pytest.raises(XhsError, match="超时") as error:
        await browser.discover(SimpleNamespace(kind="keyword", target="外贸", max_notes=20))
    assert error.value.retryable and not error.value.state


@pytest.mark.asyncio
async def test_discover_missing_access_fields_reports_adapter_issue(monkeypatch):
    monkeypatch.setattr("app.xhs.browser.LISTING_WAIT_SECONDS", 0)
    browser = listing_browser([{"search": [{"id": NOTE1, "noteCard": {"type": "video"}}]}], monkeypatch)
    with pytest.raises(XhsError, match="页面适配") as error:
        await browser.discover(SimpleNamespace(kind="keyword", target="外贸", max_notes=20))
    assert not error.value.retryable


@pytest.mark.asyncio
async def test_reply_expansion_handles_buttons_removed_during_render(monkeypatch):
    from playwright.async_api import Error as BrowserError
    class Button:
        def __init__(self, stale=False, text="展开 10 条回复"):
            self.stale, self.text = stale, text
            self.clicks = self.disposed = 0

        async def is_visible(self):
            return True

        async def inner_text(self):
            if self.stale:
                raise BrowserError("Element is not attached to DOM")
            return self.text

        async def click(self, **kwargs):
            self.clicks += 1

        async def dispose(self):
            self.disposed += 1
    buttons = [Button(), Button(stale=True), Button(), Button(text="收起回复")]
    browser = Browser()
    browser.page = SimpleNamespace(locator=lambda _: SimpleNamespace(element_handles=AsyncMock(return_value=buttons)), is_closed=lambda: False)
    monkeypatch.setattr("app.xhs.browser.asyncio.sleep", AsyncMock())
    await browser.expand_replies()
    assert [b.clicks for b in buttons] == [1, 0, 1, 0]
    assert all(b.disposed == 1 for b in buttons)
