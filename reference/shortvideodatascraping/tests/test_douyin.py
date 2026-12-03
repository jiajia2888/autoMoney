import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.douyin.browser import Browser, allowed_media
from app.douyin.data import DouyinError, normalize_comments, normalize_video, storage_state, target_url
from app.douyin.models import Account, Task, Video

V1, V2 = "7434243434343434343", "7434243434343434344"
COOKIE = "sessionid=fixture-private-session; ttwid=fixture-device"


def raw_video(identity=V1):
    return {"aweme_id": identity, "desc": "=测试文案", "create_time": 1700000000,
            "author": {"uid": "12345", "sec_uid": "MS4wLjABfixture", "nickname": "测试作者"},
            "video": {"cover": {"url_list": ["https://p3.byteimg.com/cover.jpg"]}, "duration": 12345},
            "statistics": {"digg_count": 1234, "comment_count": 20, "collect_count": 12, "share_count": 3}}


class FixtureBrowser:
    failure = None

    def __init__(self, state=None, **kwargs):
        self.state = state or storage_state(COOKIE)
        self.context = self
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def storage_state(self):
        return self.state

    def login_alive(self):
        return not self.closed

    async def guard(self):
        pass

    async def open_login(self):
        return "请手动登录"

    async def qr(self):
        return b"qr-fixture"

    async def identity(self):
        return {"user_id": "fixture-douyin-user", "nickname": "测试账号"}

    async def check(self):
        return {"identity": await self.identity(), "storage": self.state}

    async def discover(self, task):
        if self.failure:
            raise self.failure
        return {"queue": [{"id": v, "url": "https://www.douyin.com/video/" + v} for v in (V1, V2)],
                "complete": False, "reason": "未确认列表末页"}

    async def detail(self, url, task, destination):
        if self.failure:
            raise self.failure
        return {"video": raw_video(url.rsplit("/", 1)[-1]), "comments": normalize_comments([
            {"cid": "123456", "text": "一级评论", "reply_comment": [{"cid": "234567", "text": "回复"}]}],
            task.max_comments, task.replies), "complete": True, "reason": "达到上限", "media": {}}


@pytest.fixture
def douyin(tmp_path):
    FixtureBrowser.failure = None
    app = create_app(db_url=f"sqlite:///{tmp_path / 'douyin.db'}", data_dir=tmp_path,
                     start_worker=False, douyin_browser_factory=FixtureBrowser)
    with TestClient(app, headers={"X-Requested-With": "channels-console"}) as client:
        yield app, client
    FixtureBrowser.failure = None


def ready(app, client):
    r = client.post("/api/douyin/accounts", json={"name": "账号", "cookies": COOKIE, "interval": 3})
    assert r.status_code == 201, r.text
    identity = r.json()["id"]
    assert client.post(f"/api/douyin/accounts/{identity}/check").json()["state"] == "ready"
    unthrottle(app)
    return identity


def unthrottle(app):
    with app.state.factory.begin() as s:
        for a in s.scalars(select(Account)):
            a.next_at = 0


def new_task(client, **kwargs):
    r = client.post("/api/douyin/tasks", json={"kind": "keyword", "target": "咖啡", "max_videos": 2, "max_comments": 2, **kwargs})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_cookie_encryption_dedup_and_platform_isolation(douyin):
    app, c = douyin
    aid = ready(app, c)
    assert "fixture-private-session" not in c.get("/api/douyin/accounts").text
    with app.state.factory() as s:
        a = s.get(Account, aid)
        assert "fixture-private-session" not in a.secret
        assert app.state.douyin.worker.decode(a)["cookies"][0]["value"] == "fixture-private-session"
    assert c.post("/api/douyin/accounts", json={"name": "重复", "cookies": COOKIE}).status_code == 409
    assert c.get("/api/xhs/accounts").json() == []
    assert c.get("/api/nodes").json() == []


@pytest.mark.parametrize("value", ["private", "[]", '{"cookies":"private"}', 'sessionid=',
    '[{"name":"sessionid","value":"private","domain":"evil.example"}]',
    '[{"name":"sessionid","value":"private","expires":"NaN"}]',
    '[{"name":"sessionid","value":"private","path":123}]'])
def test_invalid_cookie_redaction(douyin, value):
    _, c = douyin
    r = c.post("/api/douyin/accounts", json={"name": "账号", "cookies": value})
    assert r.status_code == 422 and "private" not in r.text


@pytest.mark.parametrize("url", ["https://localhost/video/"+V1, "https://www.douyin.com.evil.example/video/"+V1,
    "https://user@www.douyin.com/video/"+V1, "https://www.douyin.com:443/video/"+V1,
    "https://www.douyin.com/user/abcdef", "https://v.douyin.com/../secret", "https://www.douyin.com/video/no-id"])
def test_target_validation(url):
    with pytest.raises(ValueError):
        target_url(url)


def test_share_variants_and_normalization():
    assert target_url(V1) == "https://www.douyin.com/video/" + V1
    assert target_url("复制链接 https://v.douyin.com/abcd123/ 打开抖音") == "https://v.douyin.com/abcd123/"
    assert target_url("https://www.douyin.com/?modal_id=" + V1) == target_url(V1)
    assert target_url("https://www.douyin.com/user/MS4wLjABabc?from=search", "creator").endswith("/user/MS4wLjABabc")
    assert storage_state("sessionid_ss=private")["cookies"][0]["domain"] == ".douyin.com"
    v = normalize_video(raw_video())
    assert (v["id"], v["duration"], v["share_count"], v["likes"]) == (V1, 12345, 3, 1234)


def test_anonymous_site_cookie_does_not_reject_session():
    state = storage_state([{"name":"", "value":"official-site-anonymous-cookie"}, {"name":"sessionid", "value":"private"}])
    assert [c["name"] for c in state["cookies"]] == ["sessionid"]


def test_comment_tree_parent_ids_and_limits():
    data = [{"cid": "111111", "text": "root", "reply_comment": [
        {"cid": "222222", "reply_id": "111111", "reply_to_reply_id": "0"},
        {"cid": "333333", "reply_id": "111111", "reply_to_reply_id": "222222"}]}]
    comments = normalize_comments(data, 100, True)
    assert (comments[2]["root_id"], comments[2]["parent_id"]) == ("111111", "222222")
    assert comments[1]["parent_id"] == "111111"
    assert len(normalize_comments(data, 2, True)) == 2
    assert len(normalize_comments(data, 100, False)) == 1
    assert len(normalize_comments(data + data, 100, True)) == 3


@pytest.mark.asyncio
async def test_end_to_end_checkpoint_csv_and_task_filters(douyin):
    app, c = douyin
    aid = ready(app, c)
    tid = new_task(c, account_id=aid)
    worker = app.state.douyin.worker
    for _ in range(3):
        unthrottle(app)
        assert await worker.tick()
    t = c.get(f"/api/douyin/tasks/{tid}").json()
    assert (t["status"], t["videos"], t["comments"], t["remaining"]) == ("partial", 2, 4, 0)
    assert "owner" not in t and "checkpoint" not in t
    assert c.get("/api/douyin/content/videos", params={"task_id":tid}).json()["total"] == 2
    assert c.get("/api/douyin/content/comments", params={"task_id":tid,"video_id":V1}).json()["total"] == 2
    csv = c.get("/api/douyin/export/videos", params={"task_id":tid}).text
    assert csv.startswith("\ufeff") and "'=测试文案" in csv
    assert "fixture-private-session" not in csv
    assert c.get(f"/api/douyin/videos/{V1}/file").status_code == 404


@pytest.mark.asyncio
async def test_pause_resume_keeps_progress_and_lease_exclusion(douyin):
    app, c = douyin
    ready(app, c)
    tid = new_task(c)
    w = app.state.douyin.worker
    claimed = w.claim()
    assert claimed and w.claim() is None
    assert c.patch(f"/api/douyin/accounts/{claimed[1].id}", json={"enabled":False}).status_code == 409
    assert c.post(f"/api/douyin/tasks/{tid}/pause").status_code == 200
    t, a, owner = claimed
    result, state = await w.execute(t, a, app.state.douyin.directory / "test.part")
    assert w.finish(t.id, a.id, owner, result, state)
    assert c.get(f"/api/douyin/tasks/{tid}").json()["status"] == "paused"
    assert c.post(f"/api/douyin/tasks/{tid}/resume").status_code == 200
    unthrottle(app)
    assert await w.tick()
    assert c.get(f"/api/douyin/tasks/{tid}").json()["videos"] == 1


@pytest.mark.asyncio
async def test_transient_retry_and_verification_account_state(douyin):
    app, c = douyin
    aid = ready(app, c)
    tid = new_task(c)
    FixtureBrowser.failure = DouyinError("加载超时", retryable=True)
    assert await app.state.douyin.worker.tick()
    assert c.get(f"/api/douyin/tasks/{tid}").json()["status"] == "waiting"
    with app.state.factory.begin() as s:
        s.get(Task, tid).available_at = 0
    unthrottle(app)
    FixtureBrowser.failure = DouyinError("请人工验证", state="verification")
    assert await app.state.douyin.worker.tick()
    assert c.get("/api/douyin/accounts").json()[0]["state"] == "verification"
    assert app.state.douyin.worker.claim() is None


@pytest.mark.asyncio
async def test_stale_worker_cannot_commit(douyin):
    app, c = douyin
    ready(app, c)
    new_task(c)
    w = app.state.douyin.worker
    t, a, owner = w.claim()
    result, state = await w.execute(t, a, app.state.douyin.directory / "test.part")
    with app.state.factory.begin() as s:
        s.get(Account, a.id).owner = "replacement"
    assert not w.finish(t.id, a.id, owner, result, state)
    assert c.get("/api/douyin/content/videos").json()["total"] == 0


@pytest.mark.asyncio
async def test_browser_identity_requires_self_response():
    b = Browser()
    b.context = SimpleNamespace(storage_state=AsyncMock(return_value=storage_state(COOKIE)))
    b.packets = [{"path":"/aweme/v1/web/user/profile/other/", "data":{"user":{"uid":"other"}}}]
    with pytest.raises(DouyinError):
        await b.identity()
    b.packets.append({"path":"/aweme/v1/web/user/profile/self/", "data":{"user":{"uid":"self","nickname":"me"}}})
    assert (await b.identity())["user_id"] == "self"


def test_comments_do_not_mix_works_and_reply_toggle():
    b = Browser()
    b.packets = [
        {"path":"/aweme/v1/web/comment/list/", "query":{"aweme_id":[V1]}, "data":{"comments":[{"cid":"123456","text":"first"}]}},
        {"path":"/aweme/v1/web/comment/list/", "query":{"aweme_id":[V2]}, "data":{"comments":[{"cid":"234567","text":"other"}]}}
    ]
    comments, _ = b.comments(V1, SimpleNamespace(max_comments=100,replies=True))
    assert [i["content"] for i in comments] == ["first"]


@pytest.mark.parametrize("url", ["http://v1.douyinvod.com/a", "https://127.0.0.1/a", "https://douyinvod.com.evil.example/a", "https://user@v1.douyinvod.com/a"])
def test_media_host_guard(url):
    assert not allowed_media(url)


@pytest.mark.asyncio
async def test_login_cancel_releases_account(douyin):
    app, c = douyin
    aid = c.post("/api/douyin/accounts", json={"name":"账号"}).json()["id"]
    result = await app.state.douyin.start_login(aid, "browser")
    attempt = app.state.douyin.logins[result["id"]]
    await app.state.douyin.stop_login(attempt, user_requested=True)
    assert attempt["status"] == "cancelled"
    with app.state.factory() as s:
        assert s.get(Account, aid).lease_until == 0


def test_ui_and_shared_request_protection(douyin):
    _, c = douyin
    assert c.get("/douyin").status_code == 200
    assert c.get("/douyin-static/app.js").status_code == 200
    assert c.post("/api/douyin/accounts", json={"name":"账号"}, headers={"Origin":"https://evil.example"}).status_code == 403


def test_reply_packet_uses_query_root_id():
    b = Browser()
    b.packets = [{"path":"/aweme/v1/web/comment/list/reply/", "query":{"item_id":[V1], "comment_id":["111111"]},
                  "data":{"comments":[{"cid":"222222", "reply_to_reply_id":"0"}]}}]
    comments, _ = b.comments(V1, SimpleNamespace(max_comments=100, replies=True))
    assert (comments[0]["root_id"], comments[0]["parent_id"]) == ("111111", "111111")


def test_unconfirmed_login_is_retained_but_not_schedulable(douyin):
    app, c = douyin
    aid = c.post("/api/douyin/accounts", json={"name":"账号"}).json()["id"]
    account, owner = app.state.douyin.lease(aid)
    app.state.douyin.cache_login_state(aid, owner, storage_state(COOKIE))
    with app.state.factory() as s:
        a = s.get(Account, aid)
        assert a.secret and a.state == "unchecked" and not a.user_id
    new_task(c)
    assert app.state.douyin.worker.claim() is None


@pytest.mark.asyncio
async def test_identity_actively_probes_when_home_did_not_emit_self():
    b = Browser()
    b.context = SimpleNamespace(storage_state=AsyncMock(return_value=storage_state(COOKIE)))
    b.page = SimpleNamespace(evaluate=AsyncMock(return_value={"status_code":0,"user":{"uid":"self-probed"}}))
    assert (await b.identity())["user_id"] == "self-probed"
    assert "credentials:'include'" in b.page.evaluate.call_args.args[0]


@pytest.mark.asyncio
async def test_reply_timeout_keeps_root_comments_and_reports_partial():
    b = Browser()
    roots = [{"cid":str(100000+i),"text":"root","reply_comment_total":3 if i==0 else 0} for i in range(10)]
    b.page_api = AsyncMock(side_effect=[{"comments":roots,"has_more":0}, asyncio.TimeoutError()])
    comments, complete, reason = await b.read_comments(V1, SimpleNamespace(max_comments=10,replies=True))
    assert len(comments) == 10 and not complete and "回复" in reason


@pytest.mark.asyncio
async def test_comment_pagination_does_not_claim_end_on_stalled_cursor():
    b = Browser()
    b.page_api = AsyncMock(return_value={"comments":[{"cid":"100000","text":"root"}],"has_more":1,"cursor":0})
    comments, complete, _ = await b.read_comments(V1, SimpleNamespace(max_comments=10,replies=False))
    assert len(comments) == 1 and not complete


@pytest.mark.asyncio
async def test_response_capture_accepts_official_reroute_and_rejects_lookalike():
    b = Browser()
    for host in ("www-hj.douyin.com", "www-hj.douyin.com.evil.example"):
        b.on_response(SimpleNamespace(url=f"https://{host}/aweme/v1/web/comment/list/reply/?item_id={V1}",
                                      json=AsyncMock(return_value={"status_code":0,"comments":[]})))
    await asyncio.gather(*list(b.pending))
    assert len(b.packets) == 1
    assert b.packets[0]["query"]["item_id"] == [V1]
