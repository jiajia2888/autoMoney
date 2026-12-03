"""Workbench comment composer backed by the persistent native comment bridge."""
from __future__ import annotations

import json
import time
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, update

from .db import Comment, CommentPublication, Node, Task, TaskVideo, Video


class ComposeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node_id: str = Field(min_length=1, max_length=36)
    video_id: str = Field(pattern=r"^\d{1,30}$")
    content: str = Field(min_length=1, max_length=1000)
    reply_comment_id: str = Field(default="", pattern=r"^\d{0,30}$")

    @field_validator("content")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("请输入评论内容")
        return value


class CommitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    commit: bool = False


class CommentClient:
    def __init__(self, node, token):
        address = urlsplit(node.base_url)
        # The shipped companion only listens on the node machine's loopback.
        # Do not silently send a local account's credentials to another service.
        if address.hostname not in ("127.0.0.1", "localhost", "::1") or address.port != 2026:
            raise HTTPException(409, "该账号尚未接入评论发布服务，当前支持本机视频号账号")
        self.client = httpx.AsyncClient(base_url="http://127.0.0.1:2027", headers={"X-Local-Auth": token}, timeout=75, trust_env=False)

    async def request(self, path, body=None):
        try:
            response = await self.client.request("GET" if body is None else "POST", "/api/channels/comment/" + path, json=body)
        except httpx.HTTPError as exc:
            raise HTTPException(503, "评论服务未连接，请启动支持评论的‘视频号桥接’，打开视频号页面并刷新后重试") from exc
        if not response.is_success:
            if response.status_code == 404:
                raise HTTPException(404, "评论服务尚未记录该请求，请保留发送记录，核对前不要重复发送")
            if response.status_code in (401, 403):
                raise HTTPException(503, "评论服务的账号凭据不匹配，请重新启动视频号桥接")
            # Native errors may contain session material. Only forward known guidance.
            try:
                detail = response.json().get("detail", "")
            except (ValueError, AttributeError):
                detail = ""
            safe = {"预览不存在或已过期，请重新预览", "请求 ID 已绑定其他预览", "请求 ID 或预览已用于其他发布，未再次发送", "需要唯一且就绪的视频号页面", "评论预览失败", "目标视频核对失败", "目标作者不一致", "目标视频文案不一致", "当前评论身份不可用"}
            raise HTTPException(409 if response.status_code < 500 else 503, detail if isinstance(detail, str) and detail in safe else "请确认微信已登录，并只保留一个已刷新的独立视频号窗口后重试")
        try:
            return response.json()
        except ValueError as exc:
            raise HTTPException(502, "评论服务返回格式异常，请检查桥接版本") from exc

    async def close(self):
        await self.client.aclose()


def install(app, factory, encryption, worker, client_factory=None):
    client_factory = client_factory or CommentClient

    def encode(value):
        return encryption.encrypt(json.dumps(value, ensure_ascii=False).encode()).decode()

    def decode(value):
        return json.loads(encryption.decrypt(value.encode()))

    def required(session, model, identity):
        record = session.get(model, identity)
        if record is None:
            raise HTTPException(404, "记录不存在")
        return record

    def public(record):
        plan = decode(record.payload)
        result = decode(record.result) if record.result else {}
        # Never expose native payloads, preview credentials, or transport errors.
        return {"id": record.id, "node_id": record.node_id, "node_name": plan["node_name"], "video_id": record.video_id,
                "state": record.state, "content": plan["content"], "reply": plan["reply"],
                "identity": plan["identity"], "target": plan["target"],
                "expires_at": plan["expires_at"], "comment_id": str(result.get("comment_id") or ""),
                "platform_ret": result.get("platform_ret"), "created_at": record.created_at, "updated_at": record.updated_at}

    def reserve(session, node, owner):
        if not node.enabled:
            raise HTTPException(409, "该账号已停用，请选择其他账号")
        now = time.time()
        changed = session.execute(update(Node).where(Node.id == node.id, Node.enabled.is_(True), Node.lease_until < now, Node.next_request_at <= now).values(lease_owner=owner, lease_until=now + 120))
        if changed.rowcount != 1:
            raise HTTPException(409, "账号正在执行请求或等待间隔，请稍后再试")

    def make_client(node):
        token = encryption.decrypt(node.secret.encode()).decode() if node.secret else ""
        return client_factory(node, token)

    def release(node_id, owner):
        with factory.begin() as session:
            worker.release(session, node_id, owner)

    def context(session, video_id, reply_id=""):
        video = required(session, Video, video_id)
        reply = None
        if reply_id:
            comment = required(session, Comment, (video_id, reply_id))
            if comment.root_id:
                raise HTTPException(409, "当前支持回复一级评论，请选择对应的主评论")
            reply = {"id": comment.id, "nickname": comment.nickname, "content": comment.content}
        return video, reply

    @app.get("/api/comment-publications/context")
    def compose_context(video_id: str, reply_comment_id: str = ""):
        with factory() as session:
            video, reply = context(session, video_id, reply_comment_id)
            suggested = session.scalar(select(Task.node_id).join(TaskVideo, TaskVideo.task_id == Task.id).where(TaskVideo.video_id == video_id, Task.node_id.is_not(None)).order_by(Task.created_at.desc()).limit(1))
            return {"video": {"id": video.id, "description": video.description, "author": video.author}, "reply": reply, "suggested_node_id": suggested}

    @app.post("/api/comment-publications/preview")
    async def preview(body: ComposeInput):
        owner = str(uuid4())
        with factory.begin() as session:
            video, reply = context(session, body.video_id, body.reply_comment_id)
            if not video.nonce_id:
                raise HTTPException(409, "该视频缺少发布所需信息，请重新采集视频详情")
            node = required(session, Node, body.node_id)
            reserve(session, node, owner)
            native_body = {"object_id": video.id, "nonce_id": video.nonce_id, "content": body.content, "reply_comment_id": body.reply_comment_id, "expected_description": video.description, "expected_author_id": video.author_id}
        client = None
        try:
            client = make_client(node)
            status = await client.request("status")
            if status.get("ready_clients") != 1:
                raise HTTPException(409, "请在微信打开一个独立视频号窗口并刷新；多个窗口时请保留一个")
            result = await client.request("preview", native_body)
            if result.get("state") != "preview" or not result.get("preview_id") or not result.get("identity", {}).get("username") or str(result.get("target", {}).get("object_id")) != body.video_id or result.get("content") != body.content or str(result.get("reply_comment_id") or "") != body.reply_comment_id:
                raise HTTPException(502, "评论预览返回不完整，请检查桥接版本")
            now = time.time()
            record = CommentPublication(id=owner, node_id=node.id, video_id=video.id, state="preview", created_at=now, updated_at=now,
                payload=encode({"node_name": node.name, "content": body.content, "reply": reply, "identity": result["identity"], "target": result["target"], "preview_id": result["preview_id"], "expires_at": now + min(int(result.get("expires_in_seconds", 300)), 300)}))
            with factory.begin() as session:
                session.add(record)
            return public(record)
        finally:
            try:
                if client:
                    await client.close()
            finally:
                release(node.id, owner)

    @app.get("/api/comment-publications")
    def publications(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)):
        with factory() as session:
            rows = session.scalars(select(CommentPublication).order_by(CommentPublication.created_at.desc()).limit(limit).offset(offset)).all()
            return {"items": [public(row) for row in rows], "total": session.scalar(select(func.count()).select_from(CommentPublication))}

    @app.post("/api/comment-publications/{identity}/publish")
    async def publish(identity: UUID, body: CommitInput):
        if body.commit is not True:
            raise HTTPException(422, "请确认预览后再发布")
        identity, owner = str(identity), str(uuid4())
        with factory.begin() as session:
            record = required(session, CommentPublication, identity)
            if record.state != "preview":
                return public(record)
            plan = decode(record.payload)
            if plan["expires_at"] <= time.time():
                raise HTTPException(409, "预览已过期，请重新预览")
            node = required(session, Node, record.node_id)
            reserve(session, node, owner)
            changed = session.execute(update(CommentPublication).where(CommentPublication.id == identity, CommentPublication.state == "preview").values(state="unknown", updated_at=time.time()))
            if changed.rowcount != 1:
                raise HTTPException(409, "该预览已提交，请查看发送记录")
        client = None
        try:
            client = make_client(node)
            try:
                result = await client.request("publish", {"request_id": identity, "preview_id": plan["preview_id"], "commit": True})
                state = result.get("state")
                if state not in ("submitted", "rejected", "unknown") or state == "submitted" and not result.get("comment_id"):
                    result, state = {}, "unknown"
            except Exception:
                result, state = {}, "unknown"
            with factory.begin() as session:
                record = required(session, CommentPublication, identity)
                record.state, record.result, record.updated_at = state, encode(result), time.time()
                return public(record)
        finally:
            try:
                if client:
                    await client.close()
            finally:
                release(node.id, owner)

    @app.get("/api/comment-publications/{identity}")
    async def publication(identity: UUID):
        with factory() as session:
            record = required(session, CommentPublication, str(identity))
            node = required(session, Node, record.node_id)
        if record.state == "unknown":
            client = None
            try:
                client = make_client(node)
                result = await client.request("requests/" + record.id)
                if result.get("state") in ("submitted", "rejected") and (result["state"] != "submitted" or result.get("comment_id")):
                    with factory.begin() as session:
                        session.execute(update(CommentPublication).where(CommentPublication.id == record.id, CommentPublication.state == "unknown").values(state=result["state"], result=encode(result), updated_at=time.time()))
            except HTTPException:
                pass
            finally:
                if client:
                    await client.close()
            with factory() as session:
                record = required(session, CommentPublication, record.id)
        return public(record)
