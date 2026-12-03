"""Persistent, explicitly submitted comments. This queue never retries a write."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from contextlib import suppress
from urllib.parse import urlsplit

from fastapi import HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .data import SITE, XhsError, session_key, storage_state, target_url
from .models import Account, Comment, Note, NoteAccess, Outbox
from .worker import lock_sqlite, uid


class OutboxInput(BaseModel):
    account_id: str = Field(min_length=1, max_length=36)
    kind: str = Field(default="comment", pattern="^(comment|reply)$")
    target: str = Field(default="", max_length=4000)
    note_id: str = Field(default="", pattern="^(?:[a-fA-F0-9]{24})?$")
    comment_id: str = Field(default="", pattern="^[a-zA-Z0-9_-]{0,100}$")
    content: str = Field(min_length=1, max_length=1000)
    request_key: str = Field(default_factory=uid, min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_message(self):
        self.content = self.content.replace("\r\n", "\n").strip()
        if not self.content or "\x00" in self.content:
            raise ValueError("评论内容不能为空或包含空字符")
        if (self.kind == "reply") != bool(self.comment_id):
            raise ValueError("回复必须指定评论 ID；一级评论不能指定回复目标")
        if self.target:
            self.target = target_url(self.target)
            match = re.fullmatch(r"/(?:explore|discovery/item)/([a-fA-F0-9]{24})/?", urlsplit(self.target).path)
            if not match:
                raise ValueError("发布请使用带笔记 ID 的完整笔记链接，可保留 xsec_token")
            target_id = match[1].lower()
            if self.note_id and self.note_id.lower() != target_id:
                raise ValueError("笔记 ID 与分享链接不一致")
            self.note_id = target_id
        if not self.note_id:
            raise ValueError("请填写笔记完整链接，或选择已归档笔记")
        self.note_id = self.note_id.lower()
        return self


def fingerprint(body):
    values = [body.account_id, body.note_id, body.kind, body.comment_id, body.content]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


class Outbound:
    def __init__(self, module):
        self.module = module
        self.factory = module.factory

    @staticmethod
    def required(session, model, identity):
        item = session.get(model, identity)
        if item is None:
            raise HTTPException(404, "小红书记录不存在")
        return item

    def recover(self, session):
        now = time.time()
        for item in session.scalars(select(Outbox).where(Outbox.status.in_(["preparing", "sending"]), Outbox.lease_until < now).order_by(Outbox.id).with_for_update()).all():
            item.status = "unknown" if item.submitted_at else "failed"
            item.message = "发送过程已中断，请到原笔记核实结果；不会自动重发" if item.submitted_at else "准备过程已中断，未发送；可重新建立草稿"
            item.owner, item.lease_until, item.updated_at = "", 0, now

    def public(self, session, item):
        account = session.get(Account, item.account_id)
        note = session.get(Note, item.note_id)
        comment = session.get(Comment, (item.note_id, item.comment_id)) if item.comment_id else None
        return {key: getattr(item, key) for key in ("id", "request_key", "account_id", "kind", "note_id", "comment_id", "content", "status", "message", "result_comment_id", "inspection", "submitted_at", "created_at", "updated_at")} | {
            "account_name": account.name if account else "", "note_title": note.title if note else "",
            "source_url": SITE + "/explore/" + item.note_id,
            "reply_to": {"nickname": comment.nickname, "content": comment.content} if comment else None,
        }

    def create(self, body):
        digest, now = fingerprint(body), time.time()
        with self.factory.begin() as session:
            lock_sqlite(session)
            # All creation and sending lock the account first on PostgreSQL too.
            account = session.scalar(select(Account).where(Account.id == body.account_id).with_for_update())
            if not account:
                raise HTTPException(404, "小红书账号不存在")
            self.recover(session)
            existing = session.scalar(select(Outbox).where(Outbox.request_key == body.request_key))
            if existing:
                if existing.fingerprint != digest:
                    raise HTTPException(409, "幂等键已用于另一条评论，请使用新的 request_key")
                return self.public(session, existing)
            existing = session.scalar(select(Outbox).where(Outbox.fingerprint == digest, Outbox.created_at > now - 86400,
                Outbox.status.notin_(["failed", "cancelled"])).order_by(Outbox.created_at.desc()).limit(1))
            if existing:
                return self.public(session, existing)
            access = session.get(NoteAccess, (account.id, body.note_id))
            url = body.target
            if not url:
                if not session.get(Note, body.note_id):
                    raise HTTPException(404, "笔记尚未归档，请提供完整笔记链接")
                url = self.module.encryption.decrypt(access.secret.encode()).decode() if access else SITE + "/explore/" + body.note_id
            item = Outbox(id=uid(), request_key=body.request_key, fingerprint=digest, account_id=body.account_id,
                kind=body.kind, note_id=body.note_id, comment_id=body.comment_id, content=body.content,
                target_secret=self.module.encryption.encrypt(url.encode()).decode(), created_at=now, updated_at=now)
            session.add(item)
            session.flush()
            return self.public(session, item)

    def get(self, identity):
        with self.factory.begin() as session:
            lock_sqlite(session)
            self.recover(session)
            return self.public(session, self.required(session, Outbox, identity))

    def claim(self, identity):
        now, owner = time.time(), uid()
        with self.factory.begin() as session:
            lock_sqlite(session)
            # Read only the FK here. Loading the object before waiting for the
            # account lock could leave a stale draft in SQLAlchemy's identity map.
            account_id = session.scalar(select(Outbox.account_id).where(Outbox.id == identity))
            if not account_id:
                raise HTTPException(404, "小红书记录不存在")
            account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
            self.recover(session)
            item = session.scalar(select(Outbox).where(Outbox.id == identity).with_for_update())
            if item.status != "draft":
                return None
            if not account.enabled or account.state != "ready" or not account.secret or not account.user_id:
                raise HTTPException(409, "请先启用账号，并完成登录和身份检测")
            if account.lease_until > now:
                raise HTTPException(409, "账号正在采集、登录或发布，请稍后再试")
            if account.next_at > now:
                raise HTTPException(409, f"账号请求间隔尚未结束，请等待 {int(account.next_at - now) + 1} 秒")
            account.owner, account.lease_until = owner, now + 180
            item.owner, item.lease_until = owner, now + 180
            item.status, item.message, item.updated_at = "preparing", "正在核对登录身份、笔记和回复目标", now
            session.flush()
            return item, account, owner

    def before_submit(self, identity, account_id, owner):
        """Commit the uncertainty boundary BEFORE the HTTP request leaves Chrome."""
        with self.factory.begin() as session:
            lock_sqlite(session)
            account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
            item = session.scalar(select(Outbox).where(Outbox.id == identity).with_for_update())
            if not account or not item or account.owner != owner or item.owner != owner or min(account.lease_until, item.lease_until) < time.time() or item.status != "preparing":
                raise XhsError("账号或发布记录已被其他操作接管，已阻止发送")
            if not account.enabled or account.state != "ready":
                raise XhsError("账号已停用或登录状态已变更，已阻止发送")
            item.status, item.message = "sending", "请求已提交，正在等待小红书回执"
            item.submitted_at = item.updated_at = time.time()

    def finish(self, identity, account_id, owner, result=None, error=None, state=None, *, dry_run=False):
        with self.factory.begin() as session:
            lock_sqlite(session)
            account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
            item = session.scalar(select(Outbox).where(Outbox.id == identity).with_for_update())
            if not item or item.owner != owner or item.lease_until < time.time():
                return
            if error:
                rejected = getattr(error, "rejected", False)
                item.status = "unknown" if item.submitted_at and not rejected else "failed"
                item.message = "发送结果待核实，请到原笔记检查；不会自动重发" if item.status == "unknown" else str(error)
            elif dry_run:
                item.status, item.message = "draft", "检查通过：发送请求已在本机拦截，尚未发布"
                item.inspection = result
            elif item.submitted_at and result and result.get("comment_id"):
                item.status, item.message = "succeeded", "小红书已返回发送成功及评论 ID"
                item.result_comment_id = result["comment_id"]
            else:
                item.status, item.message = "unknown", "未收到明确的发送成功回执，请到原笔记核实；不会自动重发"
            item.owner, item.lease_until, item.updated_at = "", 0, time.time()
            if account and account.owner == owner:
                if error and getattr(error, "state", ""):
                    account.state, account.error = error.state, str(error)
                if state:
                    account.secret = self.module.worker.encode(state)
                    account.session_key = session_key(state)
                self.module.worker.release(session, account, owner)

    async def execute(self, identity, *, dry_run=False):
        claimed = self.claim(identity)
        if not claimed:
            return self.get(identity)
        item, account, owner = claimed
        state = None
        async def operate():
            async with self.module.worker.browser_factory(self.module.worker.decode(account)) as browser:
                job = {"note_id": item.note_id, "comment_id": item.comment_id, "content": item.content,
                    "kind": item.kind, "user_id": account.user_id,
                    "url": self.module.encryption.decrypt(item.target_secret.encode()).decode()}
                result = await browser.publish_comment(job, lambda: self.before_submit(identity, account.id, owner), dry_run=dry_run)
                updated_state = None
                with suppress(Exception):
                    updated_state = storage_state(await browser.context.storage_state())
                return result, updated_state
        try:
            result, state = await asyncio.wait_for(operate(), timeout=145)
            self.finish(identity, account.id, owner, result=result, state=state, dry_run=dry_run)
        except asyncio.CancelledError:
            self.finish(identity, account.id, owner, error=XhsError("发布进程已停止，未完成发送"))
            raise
        except Exception as exc:
            error = exc if isinstance(exc, XhsError) else XhsError("浏览器操作超时或页面发生变化，请检查账号、目标链接和发送记录")
            self.finish(identity, account.id, owner, error=error)
        return self.get(identity)


def install(router, module):
    service = module.outbound = Outbound(module)

    @router.post("/outbox", status_code=201)
    def create(body: OutboxInput):
        try:
            return service.create(body)
        except IntegrityError as exc:
            raise HTTPException(409, "请求已由另一个操作保存，请查询原记录或使用新的 request_key") from exc

    @router.get("/outbox")
    def listing(offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=200)):
        with service.factory.begin() as session:
            lock_sqlite(session)
            service.recover(session)
            items = session.scalars(select(Outbox).order_by(Outbox.created_at.desc(), Outbox.id).offset(offset).limit(limit)).all()
            return {"items": [service.public(session, item) for item in items], "total": session.scalar(select(func.count()).select_from(Outbox))}

    @router.get("/outbox/{identity}")
    def detail(identity: str):
        return service.get(identity)

    @router.post("/outbox/{identity}/check")
    async def check(identity: str):
        return await service.execute(identity, dry_run=True)

    @router.post("/outbox/{identity}/send")
    async def send(identity: str):
        return await service.execute(identity)

    @router.post("/outbox/{identity}/cancel")
    def cancel(identity: str):
        with service.factory.begin() as session:
            lock_sqlite(session)
            service.recover(session)
            item = session.scalar(select(Outbox).where(Outbox.id == identity).with_for_update())
            if not item:
                raise HTTPException(404, "小红书记录不存在")
            if item.status != "draft":
                raise HTTPException(409, "只有尚未发送的草稿可以取消")
            item.status, item.message, item.updated_at = "cancelled", "已取消，尚未发送", time.time()
            return service.public(session, item)
