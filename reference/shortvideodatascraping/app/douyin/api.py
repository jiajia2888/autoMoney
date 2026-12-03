from __future__ import annotations

import asyncio
import base64
import csv
import io
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from .data import DouyinError, session_key, storage_state, target_url
from ..scan_browser import headless_login
from .models import Account, Base, Comment, Log, Video, Task, TaskComment, TaskVideo
from .worker import Worker, lock_sqlite, log, uid


class AccountInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    cookies: str = Field(default="", max_length=200000)
    interval: float = Field(default=5, ge=3, le=300)


class AccountPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    cookies: str | None = Field(default=None, max_length=200000)
    enabled: bool | None = None
    interval: float | None = Field(default=None, ge=3, le=300)


class TaskInput(BaseModel):
    kind: Literal["keyword", "creator", "url"]
    target: str = Field(min_length=1, max_length=4000)
    account_id: str | None = None
    max_videos: int = Field(default=20, ge=1, le=200)
    max_comments: int = Field(default=100, ge=0, le=2000)
    replies: bool = True
    download: bool = False

    @field_validator("target")
    @classmethod
    def stripped(cls, value):
        if not value.strip():
            raise ValueError("采集目标不能为空")
        return value.strip()


def row(item, excluded=()):
    return {c.name: getattr(item, c.name) for c in item.__table__.columns if c.name not in excluded}


def public_account(account):
    return {**row(account, ("secret", "session_key", "owner", "lease_until")), "has_session": bool(account.secret), "busy": account.lease_until > time.time()}


def required(session, model, identity, lock=False):
    item = session.get(model, identity) if not lock else session.scalar(select(model).where(model.id == identity).with_for_update())
    if not item:
        raise HTTPException(404, "抖音记录不存在")
    return item


def total(session, model, *conditions):
    return session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


def public_task(session, task):
    cp = task.checkpoint or {}
    return {**row(task, ("checkpoint", "owner", "lease_until")), "videos": total(session, TaskVideo, TaskVideo.task_id == task.id),
            "comments": total(session, TaskComment, TaskComment.task_id == task.id), "remaining": len(cp.get("queue", []))}


class Module:
    def __init__(self, engine, factory, encryption, directory, browser_factory=None):
        Base.metadata.create_all(engine)
        self.factory, self.encryption = factory, encryption
        self.directory = Path(directory) / "douyin-media"
        self.worker = Worker(factory, encryption, self.directory, **({"browser_factory": browser_factory} if browser_factory else {}))
        self.logins = {}

    def lease(self, account_id, seconds=60):
        owner, now = uid(), time.time()
        with self.factory.begin() as session:
            lock_sqlite(session)
            required(session, Account, account_id)
            result = session.execute(update(Account).where(Account.id == account_id, Account.lease_until < now).values(owner=owner, lease_until=now + seconds))
            if result.rowcount != 1:
                raise HTTPException(409, "账号正在登录、检测或采集中，请稍后再试")
            session.expire_all()
            return session.get(Account, account_id), owner

    def save_identity(self, session, account, identity):
        duplicate = session.scalar(select(Account.id).where(Account.id != account.id, Account.user_id == identity["user_id"]))
        if duplicate:
            raise DouyinError("该抖音账号已在账号池中，请更新已有账号", state="duplicate")
        # Prevent switching a pinned account to a different user silently.
        if account.user_id and account.user_id != identity["user_id"]:
            raise DouyinError("登录账号与原账号不同，请新增一个账号条目", state="needs_login")
        account.user_id, account.nickname = identity["user_id"], identity["nickname"]

    def save_session(self, account_id, owner, result=None, error=None, preserve_existing=False):
        with self.factory.begin() as session:
            lock_sqlite(session)
            account = required(session, Account, account_id, lock=True)
            if account.owner != owner or account.lease_until < time.time():
                return False
            if result:
                state = storage_state(result["storage"])
                self.save_identity(session, account, result["identity"])
                account.secret = self.worker.encode(state)
                account.session_key = session_key(state)
                account.state, account.error = "ready", ""
            elif not preserve_existing or not account.secret:
                account.state, account.error = error.state or "error", str(error)
            if result or not preserve_existing:
                account.checked_at = time.time()
            self.worker.release(session, account, owner)
            return True

    async def check(self, identity):
        account, owner = self.lease(identity)
        try:
            if not account.secret:
                raise DouyinError("请先点击扫码登录", state="needs_login")
            async with self.worker.browser_factory(self.worker.decode(account)) as browser:
                result = await asyncio.wait_for(browser.check(), timeout=45)
            self.save_session(identity, owner, result=result)
        except Exception as exc:
            error = exc if isinstance(exc, DouyinError) else DouyinError("登录检测失败，请检查浏览器和网络", retryable=True)
            self.save_session(identity, owner, error=error)
        with self.factory() as session:
            return public_account(required(session, Account, identity))

    @staticmethod
    def public_login(attempt):
        value = {key: attempt[key] for key in ("id", "account_id", "mode", "status", "message", "expires_at")}
        if attempt["status"] == "pending" and attempt.get("qr"):
            value["qr"] = attempt["qr"]
        value["diagnostics"] = attempt.get("diagnostics", {})
        return value

    def cache_login_state(self, identity, owner, state):
        """Retain a new account's encrypted session even if identity probing stalls."""
        cleaned = storage_state(state)
        with self.factory.begin() as session:
            lock_sqlite(session)
            account = required(session, Account, identity, lock=True)
            if account.owner != owner or account.lease_until < time.time() or account.user_id:
                return
            key = session_key(cleaned)
            duplicate = session.scalar(select(Account.id).where(Account.id != identity, Account.session_key == key))
            if duplicate:
                raise DouyinError("该会话已在账号池中，请使用已有账号", state="duplicate")
            account.secret, account.session_key = self.worker.encode(cleaned), key
            account.state, account.error = "unchecked", "登录会话已加密暂存，等待官网确认账号身份"

    async def start_login(self, identity, mode="qrcode"):
        duration = 1800 if mode == "browser" else 180
        account, owner = self.lease(identity, duration + 120)
        browser = self.worker.browser_factory(headless=True)
        if mode == "qrcode" and hasattr(browser, "headless"):
            browser.headless = headless_login("douyin")
        qr = None
        try:
            await browser.__aenter__()
            if mode == "browser":
                message = await asyncio.wait_for(browser.open_login(), timeout=45)
            else:
                qr = await asyncio.wait_for(browser.qr(), timeout=45)
                message = "请用抖音 App 扫码并确认登录"
        except Exception as exc:
            await browser.__aexit__(None, None, None)
            error = exc if isinstance(exc, DouyinError) else DouyinError("登录窗口加载失败，请检查浏览器和网络后重试")
            self.save_session(identity, owner, error=error, preserve_existing=True)
            raise HTTPException(409, str(error)) from exc
        # Keep only active and recent attempts; login state is intentionally ephemeral.
        for key, attempt in list(self.logins.items()):
            if attempt["expires_at"] < time.time() - 300 and attempt["task"].done():
                del self.logins[key]
        attempt = {"id": owner, "account_id": identity, "mode": mode, "status": "pending", "message": message,
                   "expires_at": time.time() + duration, "confirm": asyncio.Event(), "cancelled_by_user": False, "browser": browser,
                   "last_snapshot": 0}
        attempt["qr"] = "data:image/png;base64," + base64.b64encode(qr).decode() if qr else None
        self.logins[owner] = attempt
        attempt["task"] = asyncio.create_task(self.poll_login(browser, identity, owner))
        return {**self.public_login(attempt), **({"qr": "data:image/png;base64," + base64.b64encode(qr).decode()} if qr else {})}

    async def poll_login(self, browser, identity, owner):
        attempt = self.logins[owner]
        assisted = attempt["mode"] == "browser"
        error = DouyinError("登录等待已超时，请重新打开登录窗口", state="needs_login")
        try:
            while time.time() < attempt["expires_at"]:
                actor = attempt.get("actor")
                if actor and hasattr(self, "scan_authorized") and not self.scan_authorized(actor):
                    raise DouyinError("成员 Key 或租户已停用，请重新登录工作台", state="needs_login")
                try:
                    await asyncio.wait_for(attempt["confirm"].wait(), timeout=2)
                except asyncio.TimeoutError:
                    pass
                if time.time() >= attempt["expires_at"]:
                    break
                confirm = attempt["confirm"].is_set()
                attempt["confirm"].clear()
                if assisted and not browser.login_alive():
                    error = DouyinError("登录浏览器已关闭，未保存新的会话", state="needs_login")
                    break
                try:
                    # Do this before profile probing so a timeout never discards
                    # a successfully scanned new-account session.
                    live_state = await browser.context.storage_state()
                    if time.time() - attempt["last_snapshot"] > 5:
                        snapshots = self.directory.parent / "douyin-sessions"
                        snapshots.mkdir(parents=True, exist_ok=True)
                        temporary = snapshots / (owner + ".tmp")
                        temporary.write_text(self.worker.encode(live_state), encoding="utf-8")
                        temporary.replace(snapshots / (owner + ".enc"))
                        attempt["last_snapshot"] = time.time()
                    attempt["diagnostics"] = {"cookie_names": sorted({i.get("name", "") for i in live_state.get("cookies", [])}),
                                              "cookie_count": len(live_state.get("cookies", [])), "saved_snapshot": True}
                    if assisted:
                        try:
                            self.cache_login_state(identity, owner, live_state)
                        except ValueError as exc:
                            attempt["diagnostics"]["probe_error"] = str(exc)[:180]
                    if confirm:
                        result = await asyncio.wait_for(browser.check(), timeout=45)
                    else:
                        await browser.guard()
                        user = await browser.identity()
                        result = {"identity": user, "storage": await browser.context.storage_state()}
                    # Navigation is not required during human verification. Cookie
                    # presence and actual page identity must both be valid to save.
                    storage_state(result["storage"])
                except (DouyinError, ValueError) as exc:
                    attempt.setdefault("diagnostics", {})["probe_error"] = str(exc)[:180]
                    if not assisted and isinstance(exc, DouyinError) and exc.state == "verification":
                        raise
                    attempt["message"] = str(exc) if isinstance(exc, DouyinError) and exc.state == "verification" else "等待在浏览器中完成登录；完成后也可点击“检测并保存”" if assisted else "等待抖音 App 扫码并确认登录"
                    continue
                except Exception:
                    if not assisted:
                        raise
                    # DOM evaluation can race an ordinary user navigation.
                    attempt["message"] = "等待页面加载完成；登录后将自动保存，也可点击“检测并保存”"
                    continue
                if attempt.get("actor") and hasattr(self, "scan_authorized") and not self.scan_authorized(attempt["actor"]):
                    raise DouyinError("成员 Key 或租户已停用，未保存新的会话", state="needs_login")
                if not self.save_session(identity, owner, result=result):
                    raise DouyinError("登录会话已被其他操作替代，请重新登录")
                attempt.update(status="succeeded", message="抖音账号已登录，Cookie 和浏览器存储已加密保存")
                return
        except asyncio.CancelledError:
            error = DouyinError("已取消登录，未保存新的会话" if attempt["cancelled_by_user"] else "服务已停止，请重新登录", state="needs_login")
            raise
        except Exception as exc:
            error = exc if isinstance(exc, DouyinError) else DouyinError("保存登录会话失败，请重新登录", state="needs_login")
        finally:
            try:
                if attempt["status"] != "succeeded":
                    self.save_session(identity, owner, error=error, preserve_existing=True)
                    attempt.update(status="cancelled" if attempt["cancelled_by_user"] else "expired" if not assisted and time.time() >= attempt["expires_at"] else "failed", message=str(error))
            finally:
                await browser.__aexit__(None, None, None)

    async def stop_login(self, attempt, user_requested=False):
        if attempt["status"] != "pending":
            return
        attempt["cancelled_by_user"] = user_requested
        attempt["task"].cancel()
        await asyncio.gather(attempt["task"], return_exceptions=True)
        if attempt["status"] == "pending":
            # Also cover cancellation before the background coroutine first ran.
            error = DouyinError("已取消登录，未保存新的会话" if user_requested else "服务已停止，请重新登录", state="needs_login")
            try:
                self.save_session(attempt["account_id"], attempt["id"], error=error, preserve_existing=True)
                attempt.update(status="cancelled" if user_requested else "failed", message=str(error))
            finally:
                await attempt["browser"].__aexit__(None, None, None)

    async def close(self):
        await asyncio.gather(*(self.stop_login(a) for a in self.logins.values()), return_exceptions=True)


def install(app, engine, factory, encryption, directory, browser_factory=None):
    module = Module(engine, factory, encryption, directory, browser_factory)
    app.state.douyin = module
    router = APIRouter(prefix="/api/douyin", tags=["抖音"])

    @router.get("/overview")
    def overview():
        with factory() as session:
            return {"accounts": total(session, Account), "ready_accounts": total(session, Account, Account.enabled.is_(True), Account.state == "ready"),
                    "tasks": total(session, Task), "videos": total(session, Video), "comments": total(session, Comment)}

    @router.get("/accounts")
    def accounts():
        with factory() as session:
            return [public_account(a) for a in session.scalars(select(Account).order_by(Account.name)).all()]

    def import_cookies(account, text):
        try:
            state = storage_state(text)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            raise HTTPException(422, "Cookie 格式无效或缺少 sessionid/sessionid_ss；请导入已登录抖音网页的 Cookie") from exc
        account.secret, account.session_key = module.worker.encode(state), session_key(state)
        account.state, account.error = "unchecked", "请检测账号后开始采集"

    @router.post("/accounts", status_code=201)
    def create_account(body: AccountInput):
        try:
            with factory.begin() as session:
                account = Account(id=uid(), name=body.name, interval=body.interval)
                if body.cookies.strip():
                    import_cookies(account, body.cookies)
                session.add(account)
                session.flush()
                return public_account(account)
        except IntegrityError as exc:
            raise HTTPException(409, "该会话已导入，请更新已有账号") from exc

    @router.patch("/accounts/{identity}")
    def patch_account(identity: str, body: AccountPatch):
        try:
            with factory.begin() as session:
                lock_sqlite(session)
                account = required(session, Account, identity, lock=True)
                if account.lease_until > time.time():
                    raise HTTPException(409, "账号正在使用，请稍后修改")
                for key in ("name", "enabled", "interval"):
                    if getattr(body, key) is not None:
                        setattr(account, key, getattr(body, key))
                if body.cookies and body.cookies.strip():
                    import_cookies(account, body.cookies)
                session.flush()
                return public_account(account)
        except IntegrityError as exc:
            raise HTTPException(409, "该会话已导入其他账号") from exc

    @router.post("/accounts/{identity}/check")
    async def check_account(identity: str):
        return await module.check(identity)

    @router.post("/accounts/{identity}/login")
    async def login(identity: str, request: Request):
        result = await module.start_login(identity)
        actor = request.scope.get("jiliu_identity")
        if actor:
            module.logins[result["id"]]["actor"] = actor
            if hasattr(module, "scan_audit"):
                module.scan_audit(actor, "start_scan", "douyin:" + identity)
        return result

    @router.post("/accounts/{identity}/browser-login")
    async def browser_login(identity: str):
        return await module.start_login(identity, mode="browser")

    @router.get("/logins/{identity}")
    def login_status(identity: str):
        attempt = module.logins.get(identity)
        if not attempt:
            raise HTTPException(404, "登录会话已过期，请重新扫码")
        return module.public_login(attempt)

    @router.post("/logins/{identity}/{action}")
    async def login_action(identity: str, action: Literal["confirm", "cancel"]):
        attempt = module.logins.get(identity)
        if not attempt:
            raise HTTPException(404, "登录会话不存在，请重新打开登录窗口")
        if attempt["status"] != "pending":
            raise HTTPException(409, "本次登录已经结束")
        if action == "confirm":
            attempt["message"] = "正在检测并保存登录会话…"
            attempt["confirm"].set()
        else:
            await module.stop_login(attempt, user_requested=True)
        return module.public_login(attempt)

    @router.post("/tasks", status_code=201)
    def create_task(body: TaskInput):
        target = body.target
        if body.kind != "keyword":
            try:
                target = target_url(target, body.kind)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        elif len(target) > 100:
            raise HTTPException(422, "关键词最多 100 个字符")
        with factory.begin() as session:
            if body.account_id:
                required(session, Account, body.account_id)
            task = Task(id=uid(), **body.model_dump(exclude={"target", "max_videos"}), target=target,
                        max_videos=1 if body.kind == "url" else body.max_videos, created_at=time.time(), updated_at=time.time())
            session.add(task)
            session.flush()
            log(session, task.id, "已创建抖音采集任务，等待账号")
            return public_task(session, task)

    @router.get("/tasks")
    def tasks(status: Literal["all", "active", "paused", "succeeded", "failed", "partial"] = "all", offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
        with factory() as session:
            conditions = [] if status == "all" else [Task.status.in_(["queued", "running", "waiting"] if status == "active" else [status])]
            result = session.scalars(select(Task).where(*conditions).order_by(Task.created_at.desc()).offset(offset).limit(limit)).all()
            return {"items": [public_task(session, task) for task in result], "total": total(session, Task, *conditions)}

    @router.get("/tasks/{identity}")
    def task_detail(identity: str):
        with factory() as session:
            task = required(session, Task, identity)
            return {**public_task(session, task), "logs": [row(l) for l in session.scalars(select(Log).where(Log.task_id == identity).order_by(Log.created_at.desc()).limit(100)).all()]}

    @router.post("/tasks/{identity}/{action}")
    def task_action(identity: str, action: Literal["pause", "resume", "retry"]):
        with factory.begin() as session:
            lock_sqlite(session)
            task = required(session, Task, identity, lock=True)
            allowed = {"pause": ["queued", "running", "waiting"], "resume": ["paused"], "retry": ["failed"]}[action]
            if task.status not in allowed:
                raise HTTPException(409, "当前任务状态不支持此操作")
            task.status = "paused" if action == "pause" else "queued"
            task.reason = "已暂停，正在返回的作品会保存" if action == "pause" else "等待从已保存进度继续"
            if action == "retry":
                task.attempts, task.available_at = 0, 0
            task.updated_at = time.time()
            log(session, identity, task.reason)
            return public_task(session, task)

    def content_query(kind, q, task_id, video_id):
        model = Video if kind == "videos" else Comment
        query = select(model)
        if q:
            query = query.where((Video.title.contains(q, autoescape=True) | Video.description.contains(q, autoescape=True)) if model == Video else Comment.content.contains(q, autoescape=True))
        if task_id:
            query = query.join(TaskVideo, TaskVideo.video_id == Video.id).where(TaskVideo.task_id == task_id) if model == Video else query.join(TaskComment, (TaskComment.video_id == Comment.video_id) & (TaskComment.comment_id == Comment.id)).where(TaskComment.task_id == task_id)
        if video_id and model == Comment:
            query = query.where(Comment.video_id == video_id)
        return query

    def public_video(item):
        return {**row(item, ("media",)), "download_state": item.media.get("state", "none"), "download_error": item.media.get("error", "")}

    @router.get("/content/{kind}")
    def content(kind: Literal["videos", "comments"], q: str = "", task_id: str = "", video_id: str = "", offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=200)):
        with factory() as session:
            query = content_query(kind, q, task_id, video_id)
            model = Video if kind == "videos" else Comment
            items = session.scalars(query.order_by(model.collected_at.desc(), model.id).offset(offset).limit(limit)).all()
            return {"items": [public_video(i) if kind == "videos" else row(i) for i in items], "total": session.scalar(select(func.count()).select_from(query.subquery()))}

    @router.get("/export/{kind}")
    def export(kind: Literal["videos", "comments"], q: str = "", task_id: str = "", video_id: str = ""):
        columns = ["id", "type", "title", "description", "author", "author_id", "published_at", "likes", "comment_count", "collected_count", "share_count", "duration", "source_url", "images"] if kind == "videos" else ["id", "video_id", "root_id", "parent_id", "nickname", "content", "published_at", "likes", "images"]
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(columns)
        with factory() as session:
            items = session.scalars(content_query(kind, q, task_id, video_id).limit(100001)).all()
            if len(items) > 100000:
                raise HTTPException(413, "单次导出最多 10 万条，请按任务筛选")
            for item in items:
                values = row(item)
                cells = []
                for key in columns:
                    value = values[key]
                    value = "\n".join(value) if isinstance(value, list) else "" if value is None else str(value)
                    cells.append("'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value)
                writer.writerow(cells)
        return Response("\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="douyin-{kind}.csv"'})

    @router.get("/videos/{identity}/file")
    def media_file(identity: str):
        with factory() as session:
            video = required(session, Video, identity)
            path = Path(video.media.get("path") or "").resolve()
            if video.media.get("state") != "saved" or not path.is_relative_to(module.directory.resolve()) or not path.is_file():
                raise HTTPException(404, "视频文件尚未保存")
            return FileResponse(path, media_type="video/mp4", filename=identity + ".mp4")

    app.include_router(router)
    web = Path(__file__).parent / "web"
    app.mount("/douyin-static", StaticFiles(directory=web), name="douyin-static")

    @app.get("/douyin")
    def index():
        return FileResponse(web / "index-v2.html")

    return module
