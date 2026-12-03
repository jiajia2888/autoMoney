from __future__ import annotations

import asyncio
import base64
import csv
import io
import time
from contextlib import suppress
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from .data import BiliError, cookies, session_key, target
from .models import Account, Base, Comment, Log, Task, TaskComment, TaskVideo, Video
from .worker import Worker, lock_sqlite, log, total, uid


class AccountInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    cookies: str = Field(default="", max_length=200000)
    interval: float = Field(default=5, ge=3, le=60)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value):
        if not value.strip():
            raise ValueError("账号名称不能为空")
        return value.strip()


class AccountPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    cookies: str | None = Field(default=None, max_length=200000)
    enabled: bool | None = None
    interval: float | None = Field(default=None, ge=3, le=60)


class TaskInput(BaseModel):
    kind: Literal["keyword", "creator", "url"]
    target: str = Field(min_length=1, max_length=4000)
    account_id: str | None = None
    max_videos: int = Field(default=20, ge=1, le=1000)
    max_comments: int = Field(default=100, ge=0, le=10000)
    replies: bool = True
    download: bool = False


def row(item, excluded=()):
    return {c.name: getattr(item, c.name) for c in item.__table__.columns if c.name not in excluded}


def required(session, model, identity, lock=False):
    item = session.scalar(select(model).where(model.id == identity).with_for_update()) if lock else session.get(model, identity)
    if not item:
        raise HTTPException(404, "B 站记录不存在")
    return item


def public_account(item):
    return {**row(item, ("secret", "session_key", "owner", "lease_until")), "has_session": bool(item.secret), "busy": item.lease_until > time.time()}


def public_task(session, item):
    return {**row(item, ("checkpoint", "owner", "lease_until")), "videos": total(session, TaskVideo, TaskVideo.task_id == item.id), "comments": total(session, TaskComment, TaskComment.task_id == item.id)}


def public_video(item):
    return {**row(item, ("media",)), "download_state": item.media.get("state", "none"), "download_error": item.media.get("error", ""), "download_part": item.media.get("cid", "")}


class Module:
    def __init__(self, engine, factory, encryption, directory, client_factory=None):
        Base.metadata.create_all(engine)
        self.factory, self.encryption = factory, encryption
        self.directory = Path(directory) / "bili-media"
        self.worker = Worker(factory, encryption, self.directory, **({"client_factory": client_factory} if client_factory else {}))
        self.logins = {}

    def lease(self, identity, seconds=60):
        owner, now = uid(), time.time()
        with self.factory.begin() as session:
            lock_sqlite(session)
            required(session, Account, identity)
            if session.execute(update(Account).where(Account.id == identity, Account.lease_until < now).values(owner=owner, lease_until=now + seconds)).rowcount != 1:
                raise HTTPException(409, "账号正在登录、检测或采集中，请稍后重试")
            session.expire_all()
            return session.get(Account, identity), owner

    def save_session(self, account_id, owner, state=None, identity=None, error=None, preserve=False):
        try:
            with self.factory.begin() as session:
                lock_sqlite(session)
                account = required(session, Account, account_id, lock=True)
                if account.owner != owner or account.lease_until < time.time():
                    return False
                if state is not None:
                    if account.user_id and account.user_id != identity["user_id"]:
                        raise BiliError("登录身份与原账号不同，请新建账号条目", state="needs_login")
                    state = cookies(state)
                    duplicate = session.scalar(select(Account.id).where(Account.id != account_id, Account.user_id == identity["user_id"]))
                    if duplicate:
                        raise BiliError("该 B 站账号已在账号池中，请更新已有账号", state="duplicate")
                    account.secret, account.session_key = self.worker.encode(state), session_key(state)
                    account.user_id, account.nickname = identity["user_id"], identity["nickname"]
                    account.state, account.error, account.checked_at = "ready", "", time.time()
                elif error and not (preserve and account.secret):
                    account.state, account.error, account.checked_at = error.state or "error", str(error), time.time()
                self.worker.release(session, account, owner)
            return True
        except IntegrityError:
            raise BiliError("该会话已导入其他账号", state="duplicate") from None

    async def check(self, account_id):
        account, owner = self.lease(account_id)
        try:
            if not account.secret:
                raise BiliError("请先扫码登录或导入 Cookie", state="needs_login")
            async with self.worker.client_factory(self.worker.decode(account)) as client:
                identity = await asyncio.wait_for(client.check(), timeout=40)
                self.save_session(account_id, owner, client.state(), identity)
        except Exception as exc:
            error = exc if isinstance(exc, BiliError) else BiliError("账号检测失败，请检查网络后重试", retryable=True)
            self.save_session(account_id, owner, error=error)
        with self.factory() as session:
            return public_account(required(session, Account, account_id))

    @staticmethod
    def public_login(attempt):
        value = {k: attempt[k] for k in ("id", "account_id", "status", "message", "expires_at")}
        if attempt["status"] == "pending":
            value["qr"] = attempt.get("qr")
        return value

    async def start_login(self, account_id):
        account, owner = self.lease(account_id, 240)
        client = self.worker.client_factory()
        try:
            await client.__aenter__()
            qr = await asyncio.wait_for(client.qr(), timeout=30)
            # Render the platform's login URL locally; never disclose the poll key.
            import qrcode
            import qrcode.image.svg
            output = io.BytesIO()
            qrcode.make(qr["url"], image_factory=qrcode.image.svg.SvgPathImage, border=3).save(output)
            qr_image = "data:image/svg+xml;base64," + base64.b64encode(output.getvalue()).decode()
        except Exception as exc:
            await client.__aexit__(None, None, None)
            error = exc if isinstance(exc, BiliError) else BiliError("二维码生成失败，请检查网络和 B 站依赖")
            self.save_session(account_id, owner, error=error, preserve=True)
            raise HTTPException(409, str(error)) from None
        for key, item in list(self.logins.items()):
            if item["expires_at"] < time.time() - 300 and item["task"].done():
                self.logins.pop(key)
        attempt = dict(id=owner, account_id=account_id, status="pending", message="请使用哔哩哔哩 App 扫码并确认", expires_at=time.time() + 180)
        attempt["qr"] = qr_image
        attempt["client"] = client
        self.logins[owner] = attempt
        attempt["task"] = asyncio.create_task(self.poll_login(client, qr["qrcode_key"], attempt))
        return {**self.public_login(attempt), "qr": qr_image}

    async def poll_login(self, client, key, attempt):
        account_id, owner = attempt["account_id"], attempt["id"]
        try:
            while time.time() < attempt["expires_at"]:
                actor = attempt.get("actor")
                if actor and hasattr(self, "scan_authorized") and not self.scan_authorized(actor):
                    raise BiliError("成员 Key 或租户已停用，请重新登录工作台", state="needs_login")
                result = await asyncio.wait_for(client.poll(key), timeout=30)
                code = result.get("code")
                if code == 0:
                    identity = await asyncio.wait_for(client.check(), timeout=30)
                    if attempt.get("actor") and hasattr(self, "scan_authorized") and not self.scan_authorized(attempt["actor"]):
                        raise BiliError("成员 Key 或租户已停用，未保存新的会话", state="needs_login")
                    if not self.save_session(account_id, owner, client.state(), identity):
                        raise BiliError("登录会话已失效，请重新扫码")
                    attempt.update(status="succeeded", message="登录成功，Cookie 已加密保存")
                    return
                if code == 86038:
                    break
                if code not in (86101, 86090):
                    raise BiliError("平台返回未知扫码状态，请重新扫码")
                attempt["message"] = "已扫码，请在手机上确认" if code == 86090 else "等待扫码"
                await asyncio.sleep(2)
            attempt.update(status="expired", message="二维码已过期，请重新扫码")
        except asyncio.CancelledError:
            attempt.update(status="cancelled", message="扫码已取消")
            raise
        except Exception as exc:
            attempt.update(status="failed", message=str(exc) if isinstance(exc, BiliError) else "扫码检测失败，请重试")
        finally:
            if attempt["status"] != "succeeded":
                self.save_session(account_id, owner, error=BiliError(attempt["message"], state="needs_login"), preserve=True)
            await client.__aexit__(None, None, None)

    async def stop_login(self, attempt):
        if attempt["status"] != "pending":
            return
        attempt["task"].cancel()
        await asyncio.gather(attempt["task"], return_exceptions=True)
        if attempt["status"] == "pending":
            attempt.update(status="cancelled", message="扫码已取消")
            self.save_session(attempt["account_id"], attempt["id"], error=BiliError(attempt["message"], state="needs_login"), preserve=True)
            await attempt["client"].__aexit__(None, None, None)

    async def close(self):
        await asyncio.gather(*(self.stop_login(a) for a in self.logins.values()))
        await asyncio.gather(*(a["task"] for a in self.logins.values()), return_exceptions=True)


def install(app, engine, factory, encryption, directory, client_factory=None):
    module = Module(engine, factory, encryption, directory, client_factory)
    app.state.bilibili = module
    router = APIRouter(prefix="/api/bilibili", tags=["bilibili"])

    @router.get("/overview")
    def overview():
        with factory() as session:
            return {"accounts": total(session, Account), "ready_accounts": total(session, Account, Account.state == "ready", Account.enabled.is_(True)), "tasks": total(session, Task), "active_tasks": total(session, Task, Task.status.in_(["queued", "running", "waiting"])), "videos": total(session, Video), "comments": total(session, Comment)}

    @router.get("/accounts")
    def accounts():
        with factory() as session:
            return [public_account(a) for a in session.scalars(select(Account).order_by(Account.name)).all()]

    def import_cookies(account, value):
        try:
            state = cookies(value)
        except (ValueError, TypeError, KeyError):
            raise HTTPException(422, "Cookie 格式无效，需包含已登录 B 站的 SESSDATA") from None
        if account.user_id and state.get("DedeUserID") and account.user_id != state["DedeUserID"]:
            raise HTTPException(409, "Cookie 属于其他 B 站用户，请新建账号")
        account.secret, account.session_key = module.worker.encode(state), session_key(state)
        account.state, account.error = "unchecked", "请检测账号后开始采集"

    @router.post("/accounts", status_code=201)
    def create_account(body: AccountInput):
        try:
            with factory.begin() as session:
                item = Account(id=uid(), name=body.name, interval=body.interval)
                if body.cookies.strip():
                    import_cookies(item, body.cookies)
                session.add(item)
                session.flush()
                return public_account(item)
        except IntegrityError:
            raise HTTPException(409, "该会话已导入，请更新已有账号") from None

    @router.patch("/accounts/{identity}")
    def patch_account(identity: str, body: AccountPatch):
        try:
            with factory.begin() as session:
                lock_sqlite(session)
                item = required(session, Account, identity, lock=True)
                if item.lease_until > time.time():
                    raise HTTPException(409, "账号正在使用，请稍后修改")
                for name in ("name", "enabled", "interval"):
                    if getattr(body, name) is not None:
                        setattr(item, name, getattr(body, name))
                if body.cookies and body.cookies.strip():
                    import_cookies(item, body.cookies)
                session.flush()
                return public_account(item)
        except IntegrityError:
            raise HTTPException(409, "该会话已导入其他账号") from None

    @router.post("/accounts/{identity}/check")
    async def check(identity: str):
        return await module.check(identity)

    @router.post("/accounts/{identity}/login")
    async def login(identity: str, request: Request):
        result = await module.start_login(identity)
        actor = request.scope.get("jiliu_identity")
        if actor:
            module.logins[result["id"]]["actor"] = actor
            if hasattr(module, "scan_audit"):
                module.scan_audit(actor, "start_scan", "bilibili:" + identity)
        return result

    @router.get("/logins/{identity}")
    def login_status(identity: str):
        attempt = module.logins.get(identity)
        if not attempt:
            raise HTTPException(404, "登录会话不存在，请重新扫码")
        return module.public_login(attempt)

    @router.post("/logins/{identity}/cancel")
    async def cancel_login(identity: str):
        attempt = module.logins.get(identity)
        if not attempt:
            raise HTTPException(404, "登录会话不存在")
        await module.stop_login(attempt)
        return module.public_login(attempt)

    @router.post("/tasks", status_code=201)
    def create_task(body: TaskInput):
        try:
            value = target(body.target, body.kind)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        with factory.begin() as session:
            if body.account_id:
                required(session, Account, body.account_id)
            item = Task(id=uid(), **body.model_dump(exclude={"target", "max_videos"}), target=value, max_videos=1 if body.kind == "url" else body.max_videos, created_at=time.time(), updated_at=time.time())
            session.add(item)
            session.flush()
            log(session, item.id, "已创建 B 站任务，等待可用登录账号")
            return public_task(session, item)

    @router.get("/tasks")
    def tasks(status: Literal["all", "active", "paused", "succeeded", "partial", "failed"] = "all", offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
        conditions = [] if status == "all" else [Task.status.in_(["queued", "running", "waiting"] if status == "active" else [status])]
        with factory() as session:
            return {"items": [public_task(session, t) for t in session.scalars(select(Task).where(*conditions).order_by(Task.created_at.desc()).offset(offset).limit(limit)).all()], "total": total(session, Task, *conditions)}

    @router.get("/tasks/{identity}")
    def task_detail(identity: str):
        with factory() as session:
            return {**public_task(session, required(session, Task, identity)), "logs": [row(l) for l in session.scalars(select(Log).where(Log.task_id == identity).order_by(Log.created_at.desc()).limit(100)).all()]}

    @router.post("/tasks/{identity}/{action}")
    def task_action(identity: str, action: Literal["pause", "resume", "retry"]):
        with factory.begin() as session:
            lock_sqlite(session)
            task = required(session, Task, identity, lock=True)
            if task.status not in {"pause": ["queued", "running", "waiting"], "resume": ["paused"], "retry": ["failed"]}[action]:
                raise HTTPException(409, "当前状态不支持此操作")
            if task.lease_until > time.time() and action == "retry":
                raise HTTPException(409, "等待当前采集步骤结束后再重试")
            cp = task.checkpoint or {}
            task.status, task.reason = ("paused", "已暂停，正在返回的一页会保存") if action == "pause" else ("queued", "等待从已保存进度继续")
            if action == "resume" and cp.get("phase") == "detail" and not cp.get("queue"):
                task.status, task.reason = ("partial" if cp.get("partial") else "succeeded"), "已保存的采集范围处理完成"
            if action == "retry":
                task.attempts = 0
            task.available_at, task.updated_at = 0, time.time()
            log(session, task.id, task.reason)
            return public_task(session, task)

    def content_query(kind, q, task_id, video_id):
        model = Video if kind == "videos" else Comment
        query = select(model)
        if q:
            query = query.where((Video.title.contains(q, autoescape=True) | Video.description.contains(q, autoescape=True)) if model == Video else Comment.content.contains(q, autoescape=True))
        if task_id:
            query = query.join(TaskVideo, TaskVideo.video_id == Video.id).where(TaskVideo.task_id == task_id) if model == Video else query.join(TaskComment, (TaskComment.video_id == Comment.video_id) & (TaskComment.comment_id == Comment.id)).where(TaskComment.task_id == task_id)
        if video_id:
            query = query.where(Video.id == video_id if model == Video else Comment.video_id == video_id)
        return query

    @router.get("/content/{kind}")
    def content(kind: Literal["videos", "comments"], q: str = "", task_id: str = "", video_id: str = "", offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=200)):
        with factory() as session:
            model = Video if kind == "videos" else Comment
            query = content_query(kind, q, task_id, video_id)
            return {"items": [public_video(i) if model == Video else row(i) for i in session.scalars(query.order_by(model.collected_at.desc(), model.id).offset(offset).limit(limit)).all()], "total": session.scalar(select(func.count()).select_from(query.subquery()))}

    @router.get("/export/{kind}")
    def export(kind: Literal["videos", "comments"], q: str = "", task_id: str = "", video_id: str = ""):
        columns = ["id", "aid", "title", "description", "author_id", "author", "published_at", "duration", "views", "likes", "coins", "favorites", "shares", "danmaku_count", "comment_count", "source_url"] if kind == "videos" else ["id", "video_id", "root_id", "parent_id", "user_id", "nickname", "content", "published_at", "likes", "images"]
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(columns)
        with factory() as session:
            items = session.scalars(content_query(kind, q, task_id, video_id).limit(100001)).all()
            if len(items) > 100000:
                raise HTTPException(413, "单次导出最多 10 万条，请按任务筛选")
            for item in items:
                values, cells = row(item), []
                for name in columns:
                    value = values[name]
                    value = "\n".join(value) if isinstance(value, list) else "" if value is None else str(value)
                    cells.append("'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value)
                writer.writerow(cells)
        return Response("\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="bilibili-{kind}.csv"'})

    @router.get("/videos/{identity}/file")
    def media_file(identity: str):
        with factory() as session:
            video = required(session, Video, identity)
            path = Path(video.media.get("path") or "").resolve()
            if video.media.get("state") != "saved" or not path.is_relative_to(module.directory.resolve()) or not path.is_file():
                raise HTTPException(404, "视频文件尚未保存")
            return FileResponse(path, media_type="video/mp4", filename=video.id + ".mp4")

    app.include_router(router)
    web = Path(__file__).parent / "web"
    app.mount("/bilibili-static", StaticFiles(directory=web), name="bilibili-static")

    @app.get("/bilibili", include_in_schema=False)
    def index():
        return FileResponse(web / "index-v2.html")

    return module
