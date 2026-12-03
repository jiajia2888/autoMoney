"""Account-scoped private inbox and a manually submitted, encrypted text outbox."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from contextlib import suppress
from urllib.parse import urlsplit

from fastapi import HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .data import XhsError, session_key, storage_state
from .im_browser import IMBrowser
from .models import Account, DMConversation, DMMessage, DMOutbox
from .worker import lock_sqlite, uid


def peer_id(value):
    value = value.strip()
    if re.fullmatch(r"[a-fA-F0-9]{24}", value):
        return value.lower()
    parsed = urlsplit(value)
    match = re.fullmatch(r"/user/profile/([a-fA-F0-9]{24})/?", parsed.path)
    if parsed.scheme == "https" and parsed.hostname in ("www.xiaohongshu.com", "xiaohongshu.com") and not parsed.username and not parsed.port and match:
        return match[1].lower()
    raise ValueError("请输入 24 位用户 ID，或小红书完整用户主页链接")


class SyncInput(BaseModel):
    account_id: str = Field(min_length=1, max_length=36)
    peer_id: str = Field(default="", max_length=4000)

    @field_validator("peer_id")
    @classmethod
    def recipient(cls, value):
        return peer_id(value) if value else ""


class DraftInput(SyncInput):
    content: str = Field(min_length=1, max_length=1000)
    request_key: str = Field(default_factory=uid, min_length=1, max_length=128)

    @model_validator(mode="after")
    def normalized(self):
        self.content = self.content.replace("\r\n", "\n").strip()
        if not self.peer_id or not self.content or "\x00" in self.content:
            raise ValueError("请选择收信用户并填写私信内容，不能包含空字符")
        return self


def text_content(value, kind=1):
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            return value if kind == 1 else f"[消息类型 {kind}]"
        if not isinstance(parsed, dict):
            return value if kind == 1 else f"[消息类型 {kind}]"
        value = parsed
    if isinstance(value, dict):
        kind = value.get("contentType", value.get("content_type", kind))
        body = value.get("content", value.get("text", ""))
        return str(body) if kind == 1 and isinstance(body, (str, int, float)) else f"[消息类型 {kind}]"
    return ""


def timestamp(value):
    try:
        number = float(value or 0)
        return number / 1000 if number > 1e11 else number
    except (TypeError, ValueError):
        return 0


class Messaging:
    def __init__(self, module):
        self.module, self.factory = module, module.factory

    def encode(self, value):
        return self.module.encryption.encrypt(json.dumps(value, ensure_ascii=False).encode()).decode()

    def decode(self, value):
        return json.loads(self.module.encryption.decrypt(value.encode()))

    @staticmethod
    def required(session, model, identity):
        item = session.get(model, identity)
        if item is None:
            raise HTTPException(404, "私信记录或账号不存在")
        return item

    def recover(self, session):
        for item in session.scalars(select(DMOutbox).where(DMOutbox.status.in_(["preparing", "sending"]), DMOutbox.lease_until < time.time()).order_by(DMOutbox.id).with_for_update()).all():
            item.status = "unknown" if item.submitted_at else "failed"
            item.message = "发送中断，请到小红书核实；不会自动重发" if item.submitted_at else "准备过程已中断，未发送"
            item.owner, item.lease_until, item.updated_at = "", 0, time.time()

    def public(self, session, item):
        account = session.get(Account, item.account_id)
        data = self.decode(item.secret)
        return {key: getattr(item, key) for key in ("id", "request_key", "account_id", "peer_id", "status", "message", "result_message_id", "inspection", "submitted_at", "created_at", "updated_at")} | {
            "account_name": account.name if account else "", "content": data["content"], "nickname": data.get("nickname", ""),
            "profile_url": "https://www.xiaohongshu.com/user/profile/" + item.peer_id}

    def create(self, body):
        digest = hashlib.sha256(json.dumps([body.account_id, body.peer_id, body.content], ensure_ascii=False).encode()).hexdigest()
        now = time.time()
        with self.factory.begin() as session:
            lock_sqlite(session)
            account = session.scalar(select(Account).where(Account.id == body.account_id).with_for_update())
            if not account:
                raise HTTPException(404, "小红书账号不存在")
            if account.user_id == body.peer_id:
                raise HTTPException(422, "收信用户不能是当前发送账号")
            self.recover(session)
            existing = session.scalar(select(DMOutbox).where(DMOutbox.request_key == body.request_key))
            if existing:
                if existing.fingerprint != digest:
                    raise HTTPException(409, "该幂等键已用于另一条私信")
                return self.public(session, existing)
            existing = session.scalar(select(DMOutbox).where(DMOutbox.fingerprint == digest, DMOutbox.created_at > now - 86400,
                DMOutbox.status.notin_(["failed", "cancelled"])).order_by(DMOutbox.created_at.desc()).limit(1))
            if existing:
                return self.public(session, existing)
            item = DMOutbox(id=uid(), request_key=body.request_key, fingerprint=digest, account_id=account.id,
                peer_id=body.peer_id, secret=self.encode({"content": body.content}), created_at=now, updated_at=now)
            session.add(item)
            session.flush()
            return self.public(session, item)

    def get(self, identity):
        with self.factory.begin() as session:
            lock_sqlite(session)
            self.recover(session)
            return self.public(session, self.required(session, DMOutbox, identity))

    def claim(self, account_id="", identity=""):
        now, owner = time.time(), uid()
        with self.factory.begin() as session:
            lock_sqlite(session)
            if identity:
                account_id = session.scalar(select(DMOutbox.account_id).where(DMOutbox.id == identity))
            account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
            if not account:
                raise HTTPException(404, "私信记录或账号不存在")
            self.recover(session)
            item = session.scalar(select(DMOutbox).where(DMOutbox.id == identity).with_for_update()) if identity else None
            if identity and (not item or item.status != "draft"):
                return None
            if not account.enabled or account.state != "ready" or not account.secret or not account.user_id:
                raise HTTPException(409, "请先启用账号，并完成登录和身份检测")
            if account.lease_until > now:
                raise HTTPException(409, "账号正被登录、采集或互动任务使用，请稍后再试")
            if account.next_at > now:
                raise HTTPException(409, f"账号请求间隔尚未结束，请等待 {int(account.next_at - now) + 1} 秒")
            account.owner, account.lease_until = owner, now + 180
            if item:
                item.owner, item.lease_until = owner, now + 180
                item.status, item.message, item.updated_at = "preparing", "正在核对身份和私信收件人", now
            session.flush()
            return account, owner, item

    def before_submit(self, identity, account_id, owner):
        with self.factory.begin() as session:
            lock_sqlite(session)
            account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
            item = session.scalar(select(DMOutbox).where(DMOutbox.id == identity).with_for_update())
            if not account or not item or account.owner != owner or item.owner != owner or min(account.lease_until, item.lease_until) < time.time() or item.status != "preparing":
                raise XhsError("账号或私信记录已被接管，已阻止发送")
            if not account.enabled or account.state != "ready":
                raise XhsError("账号已停用或登录状态已变更，已阻止发送")
            item.status, item.message = "sending", "已提交私信，等待平台回执"
            item.submitted_at = item.updated_at = time.time()

    def save_sync(self, session, account, result, peer=""):
        now = time.time()
        count = 0
        for raw in result["conversations"]:
            candidate = raw.get("peer_id") or raw.get("chatUserId") or raw.get("chat_user_id")
            if not isinstance(candidate, str) or not re.fullmatch("[a-fA-F0-9]{24}", candidate) or candidate == account.user_id:
                continue  # Groups and system conversations are outside the one-to-one inbox.
            candidate = candidate.lower()
            item = session.get(DMConversation, (account.id, candidate))
            data = self.decode(item.secret) if item else {}
            info = raw.get("info") or raw
            data.update({"nickname": str(info.get("nickname") or data.get("nickname") or candidate),
                "avatar": str(info.get("avatar") or data.get("avatar") or "")})
            last = raw.get("lastMsgContent", raw.get("last_msg_content"))
            if last is not None:
                data["last_text"] = text_content(last)
            last_at = timestamp(raw.get("lastMsgTime", raw.get("last_msg_time"))) or (item.last_at if item else 0)
            if not item:
                item = DMConversation(account_id=account.id, peer_id=candidate)
                session.add(item)
            item.secret, item.last_at, item.synced_at = self.encode(data), last_at, now
            count += 1
        for raw in result.get("messages", []):
            sender = str(raw.get("sender_id", raw.get("senderId", "")))
            receiver = str(raw.get("receiver_id", raw.get("receiverId", "")))
            identity = str(raw.get("id", raw.get("messageId", "")))
            if not identity or len(identity) > 100 or raw.get("group_chat", raw.get("groupChat", raw.get("isGroupChat"))) or {sender, receiver} != {account.user_id, peer}:
                raise XhsError("私信历史含无法核实的会话记录，未保存此次同步")
            kind = raw.get("content_type", raw.get("contentType", 1))
            data = {"sender_id": sender, "receiver_id": receiver, "direction": "out" if sender == account.user_id else "in",
                "content_type": kind, "content": text_content(raw.get("content", ""), kind)}
            sent_at = timestamp(raw.get("created_at", raw.get("createdAt", raw.get("createTime", 0))))
            store_id = int(raw.get("store_id", raw.get("storeId", 0)) or 0)
            item = session.get(DMMessage, (account.id, peer, identity))
            if not item:
                item = DMMessage(account_id=account.id, peer_id=peer, id=identity)
                session.add(item)
            item.secret, item.sent_at, item.store_id = self.encode(data), sent_at, store_id
        return {"conversations": count, "messages": len(result.get("messages", [])),
            "complete": result["complete"], "scope": result["scope"], "reason": result["reason"], "synced_at": now}

    async def synchronize(self, body):
        account, owner, _ = self.claim(account_id=body.account_id)
        try:
            async def read():
                async with self.module.worker.browser_factory(self.module.worker.decode(account)) as browser:
                    adapter = IMBrowser(browser, account.user_id)
                    await adapter.open()
                    result = await adapter.sync(body.peer_id)
                    return result, storage_state(await browser.context.storage_state())
            result, state = await asyncio.wait_for(read(), 145)
            with self.factory.begin() as session:
                lock_sqlite(session)
                saved = session.scalar(select(Account).where(Account.id == account.id).with_for_update())
                if saved.owner != owner or saved.lease_until < time.time() or not saved.enabled or saved.state != "ready":
                    raise XhsError("账号状态已变更，此次私信同步未保存")
                summary = self.save_sync(session, account, result, body.peer_id)
                saved.secret, saved.session_key = self.module.worker.encode(state), session_key(state)
                self.module.worker.release(session, saved, owner)
            return summary
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if isinstance(exc, XhsError) and exc.state:
                with self.factory.begin() as session:
                    lock_sqlite(session)
                    saved = session.scalar(select(Account).where(Account.id == account.id).with_for_update())
                    if saved and saved.owner == owner and saved.lease_until > time.time():
                        saved.state, saved.error = exc.state, str(exc)
            raise HTTPException(409, str(exc) if isinstance(exc, XhsError) else "私信同步超时或页面发生变化，本地记录已保留") from exc
        finally:
            with self.factory.begin() as session:
                self.module.worker.release(session, session.get(Account, account.id), owner)

    def finish(self, identity, account_id, owner, result=None, error=None, state=None, dry_run=False):
        with self.factory.begin() as session:
            lock_sqlite(session)
            account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
            item = session.scalar(select(DMOutbox).where(DMOutbox.id == identity).with_for_update())
            if not item or item.owner != owner or item.lease_until < time.time():
                return
            data = self.decode(item.secret)
            if error:
                item.status = "unknown" if item.submitted_at and not getattr(error, "rejected", False) else "failed"
                item.message = "结果待核实，请到小红书检查；不会自动重发" if item.status == "unknown" else str(error)
            elif dry_run:
                item.status, item.message = "draft", "检查通过：私信请求已在本机拦截，尚未发送"
                item.inspection = {k: v for k, v in result.items() if k != "nickname"}
            elif item.submitted_at and result and result.get("message_id"):
                item.status, item.message, item.result_message_id = "succeeded", "小红书已返回成功回执及消息 ID", result["message_id"]
                message = session.get(DMMessage, (account_id, item.peer_id, item.result_message_id))
                if not message:
                    message = DMMessage(account_id=account_id, peer_id=item.peer_id, id=item.result_message_id)
                    session.add(message)
                message.secret = self.encode({"sender_id": account.user_id, "receiver_id": item.peer_id, "direction": "out", "content_type": 1, "content": data["content"]})
                message.sent_at, message.store_id = time.time(), 0
                conversation = session.get(DMConversation, (account_id, item.peer_id))
                if not conversation:
                    conversation = DMConversation(account_id=account_id, peer_id=item.peer_id)
                    session.add(conversation)
                contact = self.decode(conversation.secret) if conversation.secret else {}
                contact.update({"nickname": result.get("nickname") or item.peer_id, "last_text": data["content"]})
                conversation.secret = self.encode(contact)
                conversation.last_at = conversation.synced_at = message.sent_at
            else:
                item.status, item.message = "unknown", "未收到明确回执，请到小红书核实；不会自动重发"
            if result and result.get("nickname"):
                data["nickname"] = result["nickname"]
                item.secret = self.encode(data)
            item.owner, item.lease_until, item.updated_at = "", 0, time.time()
            if account and account.owner == owner:
                if error and getattr(error, "state", ""):
                    account.state, account.error = error.state, str(error)
                if state:
                    account.secret, account.session_key = self.module.worker.encode(state), session_key(state)
                self.module.worker.release(session, account, owner)

    async def execute(self, identity, *, dry_run=False):
        claimed = self.claim(identity=identity)
        if not claimed:
            return self.get(identity)
        account, owner, item = claimed
        try:
            async def send():
                async with self.module.worker.browser_factory(self.module.worker.decode(account)) as browser:
                    adapter = IMBrowser(browser, account.user_id)
                    await adapter.open()
                    job = {"id": item.id, "peer_id": item.peer_id, "content": self.decode(item.secret)["content"],
                        "user_id": account.user_id, "nickname": account.nickname}
                    result = await adapter.send(job, lambda: self.before_submit(identity, account.id, owner), dry_run=dry_run)
                    state = None
                    with suppress(Exception):
                        state = storage_state(await browser.context.storage_state())
                    return result, state
            result, state = await asyncio.wait_for(send(), 145)
            self.finish(identity, account.id, owner, result=result, state=state, dry_run=dry_run)
        except asyncio.CancelledError:
            self.finish(identity, account.id, owner, error=XhsError("私信进程已停止"))
            raise
        except Exception as exc:
            self.finish(identity, account.id, owner, error=exc if isinstance(exc, XhsError) else XhsError("私信操作超时或页面发生变化，请检查发送记录"))
        return self.get(identity)


def install(router, module):
    service = module.messaging = Messaging(module)

    @router.post("/dm/sync")
    async def sync(body: SyncInput):
        return await service.synchronize(body)

    @router.get("/dm/conversations")
    def conversations(account_id: str, offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=200)):
        with service.factory() as session:
            service.required(session, Account, account_id)
            query = select(DMConversation).where(DMConversation.account_id == account_id)
            items = session.scalars(query.order_by(DMConversation.last_at.desc(), DMConversation.peer_id).offset(offset).limit(limit)).all()
            return {"items": [service.decode(i.secret) | {"peer_id": i.peer_id, "last_at": i.last_at, "synced_at": i.synced_at} for i in items],
                "total": session.scalar(select(func.count()).select_from(query.subquery()))}

    @router.get("/dm/messages")
    def messages(account_id: str, peer: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
        try:
            peer = peer_id(peer)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with service.factory() as session:
            service.required(session, Account, account_id)
            query = select(DMMessage).where(DMMessage.account_id == account_id, DMMessage.peer_id == peer)
            items = session.scalars(query.order_by(DMMessage.sent_at.desc(), DMMessage.id).offset(offset).limit(limit)).all()
            return {"items": [service.decode(i.secret) | {"id": i.id, "sent_at": i.sent_at} for i in reversed(items)],
                "total": session.scalar(select(func.count()).select_from(query.subquery()))}

    @router.post("/dm/outbox", status_code=201)
    def create(body: DraftInput):
        try:
            return service.create(body)
        except IntegrityError as exc:
            raise HTTPException(409, "私信请求已保存，请查询原发送记录") from exc

    @router.get("/dm/outbox")
    def listing(account_id: str = "", offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=200)):
        with service.factory.begin() as session:
            lock_sqlite(session)
            service.recover(session)
            query = select(DMOutbox)
            if account_id:
                query = query.where(DMOutbox.account_id == account_id)
            items = session.scalars(query.order_by(DMOutbox.created_at.desc(), DMOutbox.id).offset(offset).limit(limit)).all()
            return {"items": [service.public(session, item) for item in items], "total": session.scalar(select(func.count()).select_from(query.subquery()))}

    @router.get("/dm/outbox/{identity}")
    def detail(identity: str):
        return service.get(identity)

    @router.post("/dm/outbox/{identity}/check")
    async def check(identity: str):
        return await service.execute(identity, dry_run=True)

    @router.post("/dm/outbox/{identity}/send")
    async def send(identity: str):
        return await service.execute(identity)

    @router.post("/dm/outbox/{identity}/cancel")
    def cancel(identity: str):
        with service.factory.begin() as session:
            lock_sqlite(session)
            service.recover(session)
            item = session.scalar(select(DMOutbox).where(DMOutbox.id == identity).with_for_update())
            if not item:
                raise HTTPException(404, "私信记录不存在")
            if item.status != "draft":
                raise HTTPException(409, "只能取消尚未发送的草稿")
            item.status, item.message, item.updated_at = "cancelled", "已取消，尚未发送", time.time()
            return service.public(session, item)
