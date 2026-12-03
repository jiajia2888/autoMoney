from __future__ import annotations

import asyncio
import csv
import hmac
import io
import os
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .bridge import BridgeError, page
from .db import Comment, Log, Node, Task, TaskComment, TaskVideo, Video, Work, database
from .security import cipher, node_url, share_url
from .worker import Worker, add_work, count, log, uid
from .workbench import install_navigation


class NodeInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    account_label: str = Field(default="", max_length=100)
    base_url: str = Field(max_length=500)
    token: str = Field(default="", max_length=2000)
    interval: float = Field(default=1.5, ge=1, le=120)
    _url = field_validator("base_url")(node_url)


class NodePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    account_label: str | None = Field(default=None, max_length=100)
    enabled: bool | None = None
    token: str | None = Field(default=None, max_length=2000)
    interval: float | None = Field(default=None, ge=1, le=120)


class TaskInput(BaseModel):
    kind: Literal["keyword", "creator", "url"]
    target: str = Field(min_length=1, max_length=2000)
    node_id: str | None = None
    max_videos: int = Field(default=20, ge=1, le=10000)
    max_comments: int = Field(default=200, ge=0, le=20000)
    replies: bool = True
    download: bool = False


def serialize(row, excluded=()):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns if c.name not in excluded}


def public_node(node):
    value = serialize(node, ("secret", "lease_owner"))
    value["has_token"] = bool(node.secret)
    value["busy"] = node.lease_until > time.time()
    return value


def comment_data(comment):
    value = serialize(comment, ("raw",))
    info = comment.raw.get("contentInfo") or {}
    value["content_type"] = comment.raw.get("contentType", 0)
    value["images"] = [
        {"url": str(item.get("url") or "") + str(item.get("token") or ""),
         "thumbnail": str(item.get("thumbUrl") or item.get("url") or "") + str((item.get("thumbUrlToken") if item.get("thumbUrl") else item.get("token")) or "")}
        for item in info.get("imageInfos") or [] if isinstance(item, dict) and item.get("url")
    ]
    return value


def csv_cell(value):
    value = "" if value is None else str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value


def create_app(db_url=None, data_dir=None, start_worker=None, bridge_factory=None, xhs_browser_factory=None, douyin_browser_factory=None, kuaishou_browser_factory=None, bilibili_client_factory=None, comment_client_factory=None, _tenant_child=False):
    directory = Path(data_dir or os.getenv("CHANNELS_DATA_DIR", "data")).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    engine, factory = database(db_url or os.getenv("DATABASE_URL") or f"sqlite:///{directory / 'channels.db'}")
    encryption = cipher(directory, use_environment=not _tenant_child)
    if start_worker is None:
        start_worker = os.getenv("CHANNELS_INLINE_WORKER", "1") != "0"
    worker = Worker(factory, encryption, media_dir=directory / "media", **({"bridge_factory": bridge_factory} if bridge_factory else {}))
    tenancy = None

    @asynccontextmanager
    async def lifespan(app):
        runner = asyncio.create_task(worker.run()) if start_worker else None
        xhs_runner = asyncio.create_task(xhs.worker.run()) if start_worker else None
        douyin_runner = asyncio.create_task(douyin.worker.run()) if start_worker else None
        kuaishou_runner = asyncio.create_task(kuaishou.worker.run()) if start_worker else None
        bilibili_runner = asyncio.create_task(bilibili.worker.run()) if start_worker else None
        try:
            if tenancy:
                await tenancy.start()
            yield
        finally:
            if hasattr(app.state, "desktop_logins"):
                await app.state.desktop_logins.close()
            if tenancy:
                await tenancy.close()
            worker.stop.set()
            for task in (runner, xhs_runner, douyin_runner, kuaishou_runner, bilibili_runner):
                if not task:
                    continue
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            await xhs.close()
            await douyin.close()
            await kuaishou.close()
            await bilibili.close()
            engine.dispose()

    app = FastAPI(title="集流 · 内容数据工作台", version="0.1.0", lifespan=lifespan)
    install_navigation(app)
    from .xhs.api import install as install_xhs
    xhs = install_xhs(app, engine, factory, encryption, directory, xhs_browser_factory)
    from .douyin.api import install as install_douyin
    douyin = install_douyin(app, engine, factory, encryption, directory, douyin_browser_factory)
    from .kuaishou.api import install as install_kuaishou
    kuaishou = install_kuaishou(app, engine, factory, encryption, directory, kuaishou_browser_factory)
    from .bilibili.api import install as install_bilibili
    bilibili = install_bilibili(app, engine, factory, encryption, directory, bilibili_client_factory)
    app.state.factory, app.state.worker, app.state.encryption = factory, worker, encryption
    from .channels_comments import install as install_comments
    install_comments(app, factory, encryption, worker, comment_client_factory)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.getenv("CHANNELS_ALLOWED_HOSTS", "127.0.0.1,localhost,[::1],testserver").split(","))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exception):
        # Pydantic's default error includes the rejected input, possibly a token.
        return JSONResponse({"detail": [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exception.errors()]}, status_code=422)

    @app.middleware("http")
    async def access(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            admin_token = os.getenv("CHANNELS_ADMIN_TOKEN", "")
            supplied = request.headers.get("authorization", "").removeprefix("Bearer ")
            if not request.scope.get("jiliu_identity") and admin_token and not hmac.compare_digest(admin_token.encode(), supplied.encode()):
                return JSONResponse({"detail": "请输入工作台访问令牌"}, status_code=401)
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                if request.headers.get("x-requested-with") != "channels-console":
                    return JSONResponse({"detail": "缺少工作台请求标识"}, status_code=403)
                origin = request.headers.get("origin")
                if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
                    return JSONResponse({"detail": "不允许跨站修改工作台数据"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith(("/api/", "/auth/", "/client-helper/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    def required(session, model, identity):
        item = session.get(model, identity)
        if not item:
            raise HTTPException(404, "记录不存在")
        return item

    def task_data(session, task):
        return {**serialize(task), "videos": count(session, TaskVideo, TaskVideo.task_id == task.id), "comments": count(session, TaskComment, TaskComment.task_id == task.id), "steps_done": count(session, Work, Work.task_id == task.id, Work.status == "done"), "steps_total": count(session, Work, Work.task_id == task.id)}

    @app.get("/healthz")
    def health():
        return {"status": "ok", "version": "0.1.0", "service": "jiliu-workbench", "mode": getattr(app.state, "workbench_mode", "unified"), "platforms": ["channels", "xhs", "douyin", "kuaishou", "bilibili"]}

    @app.get("/api/overview")
    def overview():
        with factory() as session:
            return {"nodes": count(session, Node), "ready_nodes": count(session, Node, Node.state == "ready", Node.enabled.is_(True), Node.checked_at > time.time() - 45), "tasks": count(session, Task), "active_tasks": count(session, Task, Task.status.in_(["queued", "running", "waiting"])), "videos": count(session, Video), "comments": count(session, Comment), "downloads": count(session, Video, Video.download_state == "saved")}

    @app.get("/api/nodes")
    def nodes():
        with factory() as session:
            return [public_node(n) for n in session.scalars(select(Node).order_by(Node.name)).all()]

    @app.post("/api/nodes", status_code=201)
    def add_node(body: NodeInput):
        node = Node(id=uid(), **body.model_dump(exclude={"token"}), secret=encryption.encrypt(body.token.encode()).decode() if body.token else "")
        try:
            with factory.begin() as session:
                session.add(node)
                session.flush()
                return public_node(node)
        except IntegrityError as exc:
            raise HTTPException(409, "该节点地址已经添加") from exc

    @app.patch("/api/nodes/{identity}")
    def patch_node(identity: str, body: NodePatch):
        with factory.begin() as session:
            node = required(session, Node, identity)
            values = body.model_dump(exclude_unset=True)
            if any(value is None for value in values.values()):
                raise HTTPException(422, "更新字段不能为空")
            if "token" in values:
                node.secret = encryption.encrypt(values.pop("token").encode()).decode()
                node.state, node.checked_at = "unchecked", 0
            for key, value in values.items():
                setattr(node, key, value)
            session.flush()
            return public_node(node)

    @app.post("/api/nodes/{identity}/check")
    async def check_node(identity: str):
        with factory() as session:
            required(session, Node, identity)
        await worker.check_node(identity)
        with factory() as session:
            return public_node(required(session, Node, identity))

    @app.get("/api/nodes/{identity}/creators")
    async def creators(identity: str, q: str = Query(min_length=1, max_length=100)):
        owner, now = uid(), time.time()
        with factory.begin() as session:
            node = required(session, Node, identity)
            if not node.enabled or not node.capabilities.get("search") or node.checked_at < now - 45:
                raise HTTPException(409, "请先检测并连接支持搜索的微信页面")
            result = session.execute(update(Node).where(Node.id == identity, Node.lease_until < now, Node.next_request_at <= now).values(lease_owner=owner, lease_until=now + 120))
            if result.rowcount != 1:
                raise HTTPException(409, "节点正在采集或限速等待，请稍后搜索")
        client = None
        try:
            client = worker.bridge(node)
            response = await client.request("/api/channels/contact/search", {"keyword": q})
            items, marker = page(response, ("infoList", "contactList"))
            return {"items": [i.get("contact", i) for i in items], "next_marker": marker}
        except BridgeError as exc:
            raise HTTPException(502, str(exc)) from exc
        finally:
            if client:
                await client.close()
            with factory.begin() as session:
                worker.release(session, identity, owner)

    @app.post("/api/tasks", status_code=201)
    def add_task(body: TaskInput):
        target = body.target.strip()
        if body.kind == "url":
            try:
                target = share_url(target)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        elif body.kind == "keyword" and (not target or len(target.encode()) > 100):
            raise HTTPException(422, "关键词不能为空，UTF-8长度不超过100字节")
        elif body.kind == "creator" and (not target.endswith("@finder") or len(target) > 200):
            raise HTTPException(422, "博主任务需要username（以@finder结尾），可在创建任务时搜索博主")
        now = time.time()
        with factory.begin() as session:
            if body.node_id:
                required(session, Node, body.node_id)
            task = Task(id=uid(), **body.model_dump(exclude={"target"}), target=target, created_at=now, updated_at=now)
            session.add(task)
            session.flush()
            if task.kind == "url":
                add_work(session, task.id, "detail", payload={"url": target})
            else:
                add_work(session, task.id, "discover")
            log(session, task.id, "已创建采集任务，等待可用节点")
            return task_data(session, task)

    @app.get("/api/tasks")
    def tasks(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), status: Literal["all", "active", "succeeded", "failed", "paused"] = "all"):
        with factory() as session:
            condition = [] if status == "all" else [Task.status.in_({"active": ["running", "queued", "waiting"], "failed": ["failed", "partial"]}.get(status, [status]))]
            statement = select(Task).where(*condition).order_by(Task.created_at.desc()).limit(limit).offset(offset)
            return {"items": [task_data(session, task) for task in session.scalars(statement).all()], "total": count(session, Task, *condition)}

    @app.get("/api/tasks/{identity}")
    def task_detail(identity: str):
        with factory() as session:
            return {**task_data(session, required(session, Task, identity)), "logs": [serialize(item) for item in session.scalars(select(Log).where(Log.task_id == identity).order_by(Log.created_at.desc()).limit(100)).all()]}

    @app.post("/api/tasks/{identity}/{action}")
    def task_action(identity: str, action: Literal["pause", "resume", "retry"]):
        with factory.begin() as session:
            task = required(session, Task, identity)
            if action == "pause":
                if task.status not in ("queued", "running", "waiting"):
                    raise HTTPException(409, "只有等待或采集中的任务可以暂停")
                task.status, task.reason = "paused", "已暂停；正在返回的一页会保存后停止"
            else:
                allowed = ("failed",) if action == "retry" else ("paused",)
                if task.status not in allowed:
                    raise HTTPException(409, "当前任务状态不能执行此操作")
                session.execute(update(Work).where(Work.task_id == identity, Work.status.in_(["pending", "failed"])).values(status="pending", attempts=0, available_at=0, error=""))
                unfinished = count(session, Work, Work.task_id == identity, Work.status.in_(["pending", "running"]))
                task.status = "queued" if unfinished else ("partial" if task.incomplete else "succeeded")
                task.reason = "等待继续采集" if unfinished else (task.completion_note or "现有步骤已完成")
            task.updated_at = time.time()
            log(session, identity, task.reason)
            session.flush()
            return task_data(session, task)

    def content_query(model, q, task_id, video_id=""):
        statement = select(model)
        if q:
            statement = statement.where((Video.description if model == Video else Comment.content).contains(q, autoescape=True))
        if task_id:
            if model == Video:
                statement = statement.join(TaskVideo, TaskVideo.video_id == Video.id).where(TaskVideo.task_id == task_id)
            else:
                statement = statement.join(TaskComment, (TaskComment.video_id == Comment.video_id) & (TaskComment.comment_id == Comment.id)).where(TaskComment.task_id == task_id)
        if video_id and model == Comment:
            statement = statement.where(Comment.video_id == video_id)
        return statement

    @app.get("/api/videos")
    def videos(q: str = "", task_id: str = "", limit: int = Query(30, ge=1, le=200), offset: int = Query(0, ge=0)):
        with factory() as session:
            statement = content_query(Video, q, task_id)
            total = session.scalar(select(func.count()).select_from(statement.subquery()))
            return {"items": [serialize(v, ("raw", "download_result")) for v in session.scalars(statement.order_by(Video.collected_at.desc()).limit(limit).offset(offset)).all()], "total": total}

    @app.get("/api/comments")
    def comments(q: str = "", task_id: str = "", video_id: str = "", limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
        with factory() as session:
            statement = content_query(Comment, q, task_id, video_id)
            total = session.scalar(select(func.count()).select_from(statement.subquery()))
            return {"items": [comment_data(c) for c in session.scalars(statement.order_by(Comment.collected_at.desc(), Comment.id).limit(limit).offset(offset)).all()], "total": total}

    @app.get("/api/export/{kind}")
    def export(kind: Literal["videos", "comments"], task_id: str = "", video_id: str = "", q: str = ""):
        model = Video if kind == "videos" else Comment
        columns = ["id", "description", "author", "author_id", "published_at", "likes", "comment_count", "download_state"] if model == Video else ["id", "video_id", "root_id", "parent_id", "nickname", "content", "likes", "published_at", "content_type", "image_urls"]
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(columns)
        with factory() as session:
            result = session.scalars(content_query(model, q, task_id, video_id).limit(100001)).all()
            if len(result) > 100000:
                raise HTTPException(413, "单次导出最多10万条，请按任务筛选后导出")
            for row in result:
                value = serialize(row) if model == Video else comment_data(row)
                if model == Comment:
                    value["image_urls"] = "\n".join(image["url"] for image in value["images"])
                writer.writerow([csv_cell(value[key]) for key in columns])
        return Response("\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'})

    @app.get("/api/videos/{identity}/file")
    def video_file(identity: str):
        with factory() as session:
            video = required(session, Video, identity)
            location = video.download_result.get("path")
            if video.download_state != "saved" or not location:
                raise HTTPException(404, "视频尚未下载完成")
            path = Path(location).resolve()
            if not path.is_relative_to(directory / "media") or not path.is_file():
                raise HTTPException(404, "视频文件不存在")
            return FileResponse(path, media_type="video/mp4", filename=identity + ".mp4")

    web = Path(__file__).resolve().parent / "web"
    app.mount("/static", StaticFiles(directory=web), name="static")

    @app.get("/")
    def index():
        return FileResponse(web / "index-v2.html")

    if not _tenant_child:
        from .tenancy import TenantMiddleware, TenantRegistry, install as install_tenancy

        def tenant_builder(tenant_directory):
            return create_app(db_url=f"sqlite:///{tenant_directory / 'channels.db'}", data_dir=tenant_directory,
                              start_worker=start_worker, bridge_factory=bridge_factory,
                              xhs_browser_factory=xhs_browser_factory, douyin_browser_factory=douyin_browser_factory,
                              kuaishou_browser_factory=kuaishou_browser_factory, bilibili_client_factory=bilibili_client_factory,
                              comment_client_factory=comment_client_factory, _tenant_child=True)

        tenancy = TenantRegistry(app, directory, tenant_builder)
        app.state.tenancy = tenancy
        install_tenancy(app, tenancy)
        from .local_login import install as install_desktop_logins
        install_desktop_logins(app, tenancy)
        app.add_middleware(TenantMiddleware, registry=tenancy)

    return app
