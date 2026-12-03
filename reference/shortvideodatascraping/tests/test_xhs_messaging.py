import asyncio
import time

import pytest
from sqlalchemy import select

from app.xhs.data import XhsError
from app.xhs.messaging import DraftInput, peer_id, text_content
from app.xhs.models import Account, DMConversation, DMMessage, DMOutbox
from test_xhs import account, unthrottle, xhs

PEER = "a" * 24
OTHER = "b" * 24


class IMFixture:
    calls = 0
    failure = ""
    bad_history = False

    def __init__(self, browser, user_id):
        self.user_id = user_id

    async def open(self):
        if self.failure == "before":
            raise XhsError("身份不一致，已停止发送", state="needs_login")

    async def sync(self, peer=""):
        if self.failure:
            raise XhsError("读取私信失败")
        return {"conversations": [{"chatUserId": peer or PEER, "lastMsgContent": '{"content":"私密会话预览","contentType":1}',
            "lastMsgTime": 1700000000000, "info": {"nickname": "私密联系人", "avatar": ""}}],
            "messages": [{"id": "message-1", "senderId": peer, "receiverId": "wrong-user" if self.bad_history else self.user_id,
                "createdAt": 1700000000000, "storeId": 1, "content": '{"content":"私密历史正文","contentType":1}'}] if peer else [],
            "complete": True, "scope": "history" if peer else "conversations", "reason": "已读取"}

    async def send(self, job, before_submit, *, dry_run=False):
        if dry_run:
            return {"blocked": True, "peer_id": job["peer_id"], "nickname": "收件人", "request_path": "/api/im/web/short_link/send_message"}
        before_submit()
        type(self).calls += 1
        if self.failure in ("after", "reject"):
            error = XhsError("平台拒绝或网络断开")
            error.rejected = self.failure == "reject"
            raise error
        return {"message_id": "sent-message-1", "nickname": "收件人"}


@pytest.fixture
def messaging(xhs, monkeypatch):
    app, client = xhs
    identity = account(client)
    IMFixture.calls, IMFixture.failure, IMFixture.bad_history = 0, "", False
    monkeypatch.setattr("app.xhs.messaging.IMBrowser", IMFixture)
    yield app, client, identity


def draft(client, identity, **extra):
    response = client.post("/api/xhs/dm/outbox", json={"account_id": identity, "peer_id": PEER, "content": "私密测试正文\n第二行", **extra})
    assert response.status_code == 201, response.text
    return response.json()


def test_private_drafts_encrypted_and_idempotent(messaging):
    app, client, identity = messaging
    item = draft(client, identity, request_key="request-1")
    assert item["status"] == "draft" and IMFixture.calls == 0
    assert draft(client, identity, request_key="request-1")["id"] == item["id"]
    assert draft(client, identity, request_key="request-2")["id"] == item["id"]
    assert client.post("/api/xhs/dm/outbox", json={"account_id": identity, "peer_id": PEER, "content": "另一条", "request_key": "request-1"}).status_code == 409
    with app.state.factory() as session:
        saved = session.get(DMOutbox, item["id"])
        assert "私密测试正文" not in saved.secret
        assert app.state.xhs.messaging.decode(saved.secret)["content"] == item["content"]
    assert "secret" not in item and "owner" not in item


def test_check_then_send_requires_lease_interval_and_never_duplicates(messaging):
    app, client, identity = messaging
    item = draft(client, identity)
    url = f"/api/xhs/dm/outbox/{item['id']}"
    result = client.post(url + "/check").json()
    assert result["status"] == "draft" and result["inspection"]["blocked"]
    assert result["submitted_at"] == 0 and IMFixture.calls == 0
    assert client.post(url + "/send").status_code == 409
    unthrottle(app)
    result = client.post(url + "/send").json()
    assert result["status"] == "succeeded" and result["result_message_id"] == "sent-message-1"
    assert client.post(url + "/send").json()["status"] == "succeeded"
    assert IMFixture.calls == 1
    history = client.get(f"/api/xhs/dm/messages?account_id={identity}&peer={PEER}").json()
    assert history["items"][0]["direction"] == "out" and history["items"][0]["content"] == item["content"]
    with app.state.factory() as session:
        message = session.get(DMMessage, (identity, PEER, "sent-message-1"))
        assert "私密测试正文" not in message.secret


@pytest.mark.parametrize("failure,status,calls", [("before", "failed", 0), ("after", "unknown", 1), ("reject", "failed", 1)])
def test_failure_results_do_not_retry(messaging, failure, status, calls):
    app, client, identity = messaging
    item = draft(client, identity)
    IMFixture.failure = failure
    url = f"/api/xhs/dm/outbox/{item['id']}/send"
    assert client.post(url).json()["status"] == status
    IMFixture.failure = ""
    unthrottle(app)
    assert client.post(url).json()["status"] == status
    assert IMFixture.calls == calls
    with app.state.factory() as session:
        assert not session.get(Account, identity).owner


def test_sync_preserves_encryption_dedup_and_account_isolation(messaging):
    app, client, identity = messaging
    body = {"account_id": identity, "peer_id": PEER}
    for _ in range(2):
        unthrottle(app)
        assert client.post("/api/xhs/dm/sync", json=body).json()["messages"] == 1
    chats = client.get(f"/api/xhs/dm/conversations?account_id={identity}").json()
    messages = client.get(f"/api/xhs/dm/messages?account_id={identity}&peer={PEER}").json()
    assert chats["total"] == messages["total"] == 1
    assert messages["items"][0]["sent_at"] == 1700000000
    assert messages["items"][0]["content"] == "私密历史正文"
    with app.state.factory() as session:
        conversation = session.get(DMConversation, (identity, PEER))
        message = session.get(DMMessage, (identity, PEER, "message-1"))
        assert "私密" not in conversation.secret and "私密" not in message.secret
    assert client.get(f"/api/xhs/dm/messages?account_id={identity}&peer={OTHER}").json()["total"] == 0
    with app.state.factory.begin() as session:
        session.add(Account(id="other-account", name="另一个账号"))
    assert client.get("/api/xhs/dm/conversations?account_id=other-account").json()["total"] == 0
    assert client.get(f"/api/xhs/dm/messages?account_id=other-account&peer={PEER}").json()["total"] == 0


def test_bad_history_rolls_back_and_read_failure_releases_lease(messaging):
    app, client, identity = messaging
    body = {"account_id": identity, "peer_id": PEER}
    IMFixture.bad_history = True
    assert client.post("/api/xhs/dm/sync", json=body).status_code == 409
    assert client.get(f"/api/xhs/dm/conversations?account_id={identity}").json()["total"] == 0
    IMFixture.bad_history = False
    unthrottle(app)
    assert client.post("/api/xhs/dm/sync", json=body).status_code == 200
    IMFixture.failure = "after"
    unthrottle(app)
    assert client.post("/api/xhs/dm/sync", json=body).status_code == 409
    assert client.get(f"/api/xhs/dm/messages?account_id={identity}&peer={PEER}").json()["total"] == 1
    with app.state.factory() as session:
        assert not session.get(Account, identity).owner


def test_lease_fencing_and_cancellation(messaging):
    app, client, identity = messaging
    service = app.state.xhs.messaging
    item = draft(client, identity)
    saved, owner, job = service.claim(identity=item["id"])
    assert service.claim(identity=item["id"]) is None
    assert client.post("/api/xhs/dm/sync", json={"account_id": identity}).status_code == 409
    with app.state.factory.begin() as session:
        session.get(Account, identity).owner = "different-owner"
    with pytest.raises(XhsError, match="接管"):
        service.before_submit(job.id, identity, owner)
    assert IMFixture.calls == 0
    # A second independent draft can be cancelled without touching the active write.
    other = draft(client, identity, content="另一条私信")
    url = f"/api/xhs/dm/outbox/{other['id']}"
    assert client.post(url + "/cancel").json()["status"] == "cancelled"
    assert client.post(url + "/send").json()["status"] == "cancelled"


@pytest.mark.parametrize("submitted,status", [(0, "failed"), (1, "unknown")])
def test_process_crash_recovery_never_requeues(messaging, submitted, status):
    app, client, identity = messaging
    item = draft(client, identity)
    with app.state.factory.begin() as session:
        saved = session.get(DMOutbox, item["id"])
        saved.status, saved.submitted_at, saved.lease_until = "sending", submitted, time.time()-1
    assert client.get(f"/api/xhs/dm/outbox/{item['id']}").json()["status"] == status
    assert client.post(f"/api/xhs/dm/outbox/{item['id']}/send").json()["status"] == status
    assert IMFixture.calls == 0


@pytest.mark.parametrize("extra", [{"peer_id": "昵称"}, {"peer_id": "https://attacker.example/user/profile/"+PEER},
    {"peer_id": "https://www.xiaohongshu.com/explore/"+PEER}, {"peer_id": ""}, {"content": "  "}, {"content": "x"*1001}, {"content": "a\x00b"}])
def test_invalid_recipient_and_content(messaging, extra):
    _, client, identity = messaging
    assert client.post("/api/xhs/dm/outbox", json={"account_id": identity,"peer_id": PEER, "content":"测试", **extra}).status_code == 422
    assert IMFixture.calls == 0


def test_profile_parsing_and_nontext_messages():
    assert peer_id("https://www.xiaohongshu.com/user/profile/"+PEER+"?xsec_token=secret") == PEER
    assert text_content('{"content":"你好","contentType":1}') == "你好"
    assert text_content('{"content":"image detail","contentType":2}') == "[消息类型 2]"


def test_api_write_protection_and_private_cache_headers(messaging):
    _, client, identity = messaging
    response = client.get(f"/api/xhs/dm/conversations?account_id={identity}")
    assert response.headers["cache-control"] == "no-store"
    assert client.post("/api/xhs/dm/sync", json={"account_id":identity}, headers={"X-Requested-With":""}).status_code == 403
