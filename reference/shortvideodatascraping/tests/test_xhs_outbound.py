import asyncio
import time

import pytest
from sqlalchemy import select

from app.xhs.data import XhsError
from app.xhs.models import Account, NoteAccess, Outbox
from app.xhs.outbound import OutboxInput
from app.xhs.publisher import acknowledged, validate_payload
from test_xhs import BrowserFixture, NOTE1, account, task, unthrottle, xhs


class PublishingFixture(BrowserFixture):
    calls = 0
    checks = 0
    failure = ""

    async def publish_comment(self, job, before_submit, *, dry_run=False):
        if self.failure == "before":
            raise XhsError("目标评论不存在，未发送")
        assert job["user_id"] == "test-xhs-user"
        if dry_run:
            type(self).checks += 1
            return {"request_path": "/api/sns/web/v1/comment/post", "payload_keys": ["note_id", "content"], "blocked": True, "note_id": job["note_id"]}
        before_submit()
        type(self).calls += 1
        if self.failure == "after":
            raise XhsError("发送后网络断开")
        if self.failure == "reject":
            error = XhsError("平台拒绝发送")
            error.rejected = True
            raise error
        return {"comment_id": "sent-comment-123"}


def draft(client, identity, **extra):
    response = client.post("/api/xhs/outbox", json={"account_id": identity, "target": f"https://www.xiaohongshu.com/explore/{NOTE1}?xsec_token=private-access-token",
        "content": "测试评论\n保留换行", **extra})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def outbound(xhs):
    app, client = xhs
    identity = account(client)
    PublishingFixture.calls = PublishingFixture.checks = 0
    PublishingFixture.failure = ""
    app.state.xhs.worker.browser_factory = PublishingFixture
    yield app, client, identity
    PublishingFixture.failure = ""


def test_drafts_do_not_send_encrypt_urls_and_keep_content(outbound):
    app, client, identity = outbound
    item = draft(client, identity)
    assert item["status"] == "draft" and item["content"] == "测试评论\n保留换行"
    assert "private-access-token" not in client.get("/api/xhs/outbox").text
    with app.state.factory() as session:
        saved = session.get(Outbox, item["id"])
        assert "private-access-token" not in saved.target_secret
        assert "private-access-token" in app.state.encryption.decrypt(saved.target_secret.encode()).decode()
    assert PublishingFixture.calls == 0


def test_checks_never_submit_and_repeated_send_is_idempotent(outbound):
    app, client, identity = outbound
    item = draft(client, identity, request_key="client-request-1")
    result = client.post(f"/api/xhs/outbox/{item['id']}/check").json()
    assert result["status"] == "draft" and result["inspection"]["blocked"] is True
    assert result["submitted_at"] == 0 and PublishingFixture.calls == 0
    assert client.post(f"/api/xhs/outbox/{item['id']}/send").status_code == 409  # Account interval applies to writes.
    unthrottle(app)
    result = client.post(f"/api/xhs/outbox/{item['id']}/send").json()
    assert result["status"] == "succeeded" and result["result_comment_id"] == "sent-comment-123"
    assert result["submitted_at"] > 0
    assert client.post(f"/api/xhs/outbox/{item['id']}/send").json()["id"] == item["id"]
    assert draft(client, identity, request_key="client-request-1")["id"] == item["id"]
    assert draft(client, identity, request_key="new-key-same-comment")["id"] == item["id"]
    assert PublishingFixture.calls == 1
    response = client.post("/api/xhs/outbox", json={"account_id": identity, "target": item["source_url"], "content": "另一条内容", "request_key": "client-request-1"})
    assert response.status_code == 409


@pytest.mark.parametrize("failure,status,calls", [("before", "failed", 0), ("after", "unknown", 1), ("reject", "failed", 1)])
def test_no_retries_after_failure_or_uncertain_send(outbound, failure, status, calls):
    app, client, identity = outbound
    PublishingFixture.failure = failure
    item = draft(client, identity)
    result = client.post(f"/api/xhs/outbox/{item['id']}/send").json()
    assert result["status"] == status
    PublishingFixture.failure = ""
    unthrottle(app)
    assert client.post(f"/api/xhs/outbox/{item['id']}/send").json()["status"] == status
    assert PublishingFixture.calls == calls
    with app.state.factory() as session:
        saved = session.get(Account, identity)
        assert not saved.owner and saved.lease_until == 0


def test_account_lock_blocks_sending_and_stale_writer_is_fenced(outbound):
    app, client, identity = outbound
    item = draft(client, identity)
    owner = "crawler-owner"
    with app.state.factory.begin() as session:
        saved = session.get(Account, identity)
        saved.owner, saved.lease_until = owner, time.time() + 60
    assert client.post(f"/api/xhs/outbox/{item['id']}/send").status_code == 409
    with app.state.factory.begin() as session:
        session.get(Account, identity).lease_until = 0
    service = app.state.xhs.outbound
    job, saved, sender = service.claim(item["id"])
    assert service.claim(item["id"]) is None
    with app.state.factory.begin() as session:
        session.get(Account, identity).owner = "new-owner"
    with pytest.raises(XhsError, match="接管"):
        service.before_submit(job.id, identity, sender)
    assert PublishingFixture.calls == 0


@pytest.mark.parametrize("submitted,status", [(0, "failed"), (1, "unknown")])
def test_crash_recovery_does_not_requeue(outbound, submitted, status):
    app, client, identity = outbound
    item = draft(client, identity)
    with app.state.factory.begin() as session:
        saved = session.get(Outbox, item["id"])
        saved.status = "sending" if submitted else "preparing"
        saved.owner, saved.lease_until, saved.submitted_at = "old-owner", time.time() - 1, submitted
    result = client.get(f"/api/xhs/outbox/{item['id']}").json()
    assert result["status"] == status
    assert client.post(f"/api/xhs/outbox/{item['id']}/send").json()["status"] == status
    assert PublishingFixture.calls == 0


def test_cancelled_draft_cannot_be_sent(outbound):
    _, client, identity = outbound
    item = draft(client, identity)
    assert client.post(f"/api/xhs/outbox/{item['id']}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/xhs/outbox/{item['id']}/send").json()["status"] == "cancelled"
    assert PublishingFixture.calls == 0


@pytest.mark.parametrize("extra", [{"kind": "reply"}, {"comment_id": "c1"}, {"content": "   "}, {"content": "x" * 1001},
    {"kind": "reply", "comment_id": 'bad"]'}, {"note_id": "b" * 24}, {"target": "https://attacker.example/explore/" + NOTE1}])
def test_invalid_targets_and_content_rejected(outbound, extra):
    _, client, identity = outbound
    response = client.post("/api/xhs/outbox", json={"account_id": identity, "target": "https://www.xiaohongshu.com/explore/" + NOTE1, "content": "测试", **extra})
    assert response.status_code == 422
    assert PublishingFixture.calls == 0


def test_reply_payload_must_match_exact_target():
    job = {"note_id": NOTE1, "comment_id": "c1", "content": "回复内容"}
    validate_payload({"note_id": NOTE1, "target_comment_id": "c1", "content": "回复内容", "at_users": []}, job)
    for body in [{"note_id": NOTE1, "content": "回复内容"}, {"note_id": NOTE1, "content": "回复内容", "target_comment_id": "c2"},
                 {"note_id": "b" * 24, "content": "回复内容", "target_comment_id": "c1"}]:
        with pytest.raises(XhsError):
            validate_payload(body, job)


def test_success_requires_platform_ack_and_comment_id():
    job = {"note_id": NOTE1, "comment_id": "", "content": "测试"}
    assert acknowledged(200, {"success": True, "code": 0, "data": {"comment": {"id": "platform-id", "content": "测试"}}}, job)["comment_id"] == "platform-id"
    for status, body in [(200, {"success": True, "data": {}}), (502, {}), (200, {"success": True, "data": {"comment": {"id": "c1", "note_id": "b" * 24}}})]:
        with pytest.raises(XhsError):
            acknowledged(status, body, job)
    with pytest.raises(XhsError) as exc:
        acknowledged(200, {"success": False, "code": -1, "msg": "请在网页检查账号状态"}, job)
    assert exc.value.rejected
    assert "请在网页检查账号状态" in str(exc.value)


def test_phone_binding_rejection_preserves_platform_reason():
    job = {"note_id": NOTE1, "comment_id": "", "content": "评论功能测试"}
    with pytest.raises(XhsError) as exc:
        acknowledged(200, {"code": -9042, "success": False, "msg": "先绑定手机号才能正常发布评论哦", "data": None}, job)
    assert exc.value.rejected is True
    assert "-9042" in str(exc.value) and "先绑定手机号才能正常发布评论哦" in str(exc.value)
    # A publishing restriction must not invalidate a still-working read session.
    assert not exc.value.state


def test_crawler_saves_account_bound_encrypted_access_for_publishing(xhs):
    app, client = xhs
    identity = account(client)
    task(client)
    for _ in range(2):
        unthrottle(app)
        assert asyncio.run(app.state.xhs.worker.tick())
    with app.state.factory() as session:
        access = session.get(NoteAccess, (identity, NOTE1))
        assert access and "fixture-token" not in access.secret
    item = client.post("/api/xhs/outbox", json={"account_id": identity, "note_id": NOTE1, "kind": "reply", "comment_id": "c1", "content": "回复"}).json()
    assert item["reply_to"]["content"] == "一级评论"
    with app.state.factory() as session:
        saved = session.get(Outbox, item["id"])
        assert "fixture-token" in app.state.encryption.decrypt(saved.target_secret.encode()).decode()
