from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select, update

from .browser import Browser
from ..scan_browser import server_browser_factory
from .data import DouyinError, normalize_video
from .models import Account, Comment, Log, Video, VideoAccess, Task, TaskComment, TaskVideo


def uid():
    return str(uuid4())


def log(session, task_id, message):
    session.add(Log(id=uid(), task_id=task_id, message=message, created_at=time.time()))


def lock_sqlite(session):
    if session.bind.dialect.name == "sqlite":
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")


class Worker:
    def __init__(self, factory, encryption, directory, browser_factory=Browser):
        self.factory, self.encryption = factory, encryption
        self.directory, self.browser_factory = Path(directory), server_browser_factory(browser_factory)

    def decode(self, account):
        return json.loads(self.encryption.decrypt(account.secret.encode())) if account.secret else None

    def encode(self, state):
        return self.encryption.encrypt(json.dumps(state, ensure_ascii=False).encode()).decode()

    def claim(self):
        now = time.time()
        with self.factory.begin() as session:
            lock_sqlite(session)
            tasks = session.scalars(select(Task).where(Task.status.in_(["queued", "running", "waiting"]), Task.lease_until < now, Task.available_at <= now).order_by(Task.updated_at)).all()
            for task in tasks:
                query = select(Account).where(Account.enabled.is_(True), Account.state == "ready", Account.lease_until < now, Account.next_at <= now)
                if task.account_id:
                    query = query.where(Account.id == task.account_id)
                account = session.scalar(query.order_by(Account.next_at).limit(1))
                if not account:
                    bound = session.get(Account, task.account_id) if task.account_id else None
                    reason = (bound.error or "账号已停用") if bound and (bound.state != "ready" or not bound.enabled) else "等待可用抖音会话或账号请求间隔"
                    task.status, task.reason = "waiting", reason
                    continue
                owner = uid()
                claimed = session.execute(update(Account).where(Account.id == account.id, Account.lease_until < now, Account.enabled.is_(True), Account.state == "ready").values(owner=owner, lease_until=now + 240))
                if claimed.rowcount != 1:
                    continue
                claimed_task = session.execute(update(Task).where(Task.id == task.id, Task.lease_until < now, Task.status.in_(["queued", "running", "waiting"])).values(owner=owner, lease_until=now + 240, account_id=account.id, status="running", reason="正在读取抖音页面", updated_at=now, attempts=Task.attempts + 1))
                if claimed_task.rowcount != 1:
                    session.execute(update(Account).where(Account.id == account.id, Account.owner == owner).values(owner="", lease_until=0))
                    continue
                session.expire_all()
                return session.get(Task, task.id), session.get(Account, account.id), owner
        return None

    def release(self, session, account, owner):
        session.execute(update(Account).where(Account.id == account.id, Account.owner == owner).values(owner="", lease_until=0, next_at=time.time() + account.interval))

    async def tick(self):
        claimed = self.claim()
        if not claimed:
            return False
        task, account, owner = claimed
        temporary = self.directory / f"{task.id}.{owner}.part"
        try:
            result, state = await asyncio.wait_for(self.execute(task, account, temporary), timeout=185)
            self.finish(task.id, account.id, owner, result, state)
        except asyncio.CancelledError:
            temporary.unlink(missing_ok=True)
            raise
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            error = exc if isinstance(exc, DouyinError) else DouyinError("读取抖音页面超时或网络异常，请检查网络后重试", retryable=True)
            self.fail(task.id, account.id, owner, error)
        return True

    async def execute(self, task, account, temporary):
        async with self.browser_factory(self.decode(account)) as browser:
            checkpoint = task.checkpoint or {}
            if not checkpoint.get("discovered"):
                result = {"discovery": {"queue": [{"url": task.target}], "complete": True, "reason": "指定作品"}} if task.kind == "url" else {"discovery": await browser.discover(task)}
            else:
                queue = checkpoint.get("queue") or []
                result = await browser.detail(queue[0]["url"], task, temporary)
            state = await browser.context.storage_state()
            return result, state

    def owned(self, session, task_id, account_id, owner):
        account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
        task = session.scalar(select(Task).where(Task.id == task_id).with_for_update())
        valid = task and account and task.owner == owner == account.owner and min(task.lease_until, account.lease_until) > time.time()
        return task, account, valid

    def finish(self, task_id, account_id, owner, result, state):
        with self.factory.begin() as session:
            lock_sqlite(session)
            task, account, valid = self.owned(session, task_id, account_id, owner)
            media = result.get("media") or {}
            if not valid:
                if media.get("path"):
                    path = Path(media["path"]).resolve()
                    if path.is_relative_to(self.directory.resolve()) and path.suffix == ".part":
                        path.unlink(missing_ok=True)
                return False
            cp = dict(task.checkpoint or {})
            if "discovery" in result:
                discovery = result["discovery"]
                cp.update(discovered=True, queue=discovery["queue"][:task.max_videos], done=[], partial=not discovery["complete"], videos=[discovery["reason"]])
                log(session, task.id, f"发现 {len(cp['queue'])} 条作品；" + discovery["reason"])
            else:
                values = normalize_video(result["video"])
                identity = values["id"]
                expected = (cp.get("queue") or [{}])[0].get("id")
                if expected and identity != expected:
                    raise DouyinError("作品 ID 与待采目标不一致，停止保存")
                if media.get("state") == "saved":
                    source = Path(media["path"]).resolve()
                    if not source.is_relative_to(self.directory.resolve()) or source.suffix != ".part":
                        raise DouyinError("下载文件路径无效")
                    destination = self.directory / (identity + "." + media["sha256"] + ".mp4")
                    source.replace(destination)
                    media = {**media, "path": str(destination.resolve())}
                video = session.get(Video, identity)
                if video:
                    for key, value in values.items():
                        setattr(video, key, value)
                else:
                    video = Video(**values)
                    session.add(video)
                if media:
                    video.media = media
                session.flush()
                access_url = (cp.get("queue") or [{}])[0].get("url")
                if access_url:
                    access = session.get(VideoAccess, (account.id, identity))
                    encrypted = self.encryption.encrypt(access_url.encode()).decode()
                    if access:
                        access.secret, access.updated_at = encrypted, time.time()
                    else:
                        session.add(VideoAccess(account_id=account.id, video_id=identity, secret=encrypted, updated_at=time.time()))
                if not session.get(TaskVideo, (task.id, identity)):
                    session.add(TaskVideo(task_id=task.id, video_id=identity))
                for item in result["comments"][:task.max_comments]:
                    comment_values = {**item, "video_id": identity}
                    existing = session.get(Comment, (identity, item["id"]))
                    if existing:
                        for key, value in comment_values.items():
                            setattr(existing, key, value)
                    else:
                        session.add(Comment(**comment_values))
                    if not session.get(TaskComment, (task.id, identity, item["id"])):
                        session.add(TaskComment(task_id=task.id, video_id=identity, comment_id=item["id"]))
                cp["queue"] = cp.get("queue", [])[1:]
                cp["done"] = list(dict.fromkeys(cp.get("done", []) + [identity]))
                cp["partial"] = cp.get("partial", False) or not result["complete"] or media.get("state") == "failed"
                if not result["complete"]:
                    cp["videos"] = list(dict.fromkeys(cp.get("videos", []) + [result["reason"]]))[-20:]
                if media.get("state") == "failed":
                    cp["videos"] = list(dict.fromkeys(cp.get("videos", []) + [media["error"]]))[-20:]
                log(session, task.id, f"已保存作品 {identity}，{len(result['comments'])} 条评论；" + result["reason"])
            task.checkpoint, task.owner, task.lease_until, task.attempts = cp, "", 0, 0
            task.updated_at = time.time()
            account.secret = self.encode(state)
            if task.status != "paused":
                if cp.get("queue"):
                    task.status, task.reason = "queued", f"已保存 {len(cp.get('done', []))} 条作品，等待下一条"
                else:
                    task.status = "partial" if cp.get("partial") else "succeeded"
                    task.reason = "；".join(cp.get("videos", [])) or "采集范围处理完成"
                    log(session, task.id, ("部分完成：" if cp.get("partial") else "已完成：") + task.reason)
            self.release(session, account, owner)
            return True

    def fail(self, task_id, account_id, owner, error):
        with self.factory.begin() as session:
            lock_sqlite(session)
            task, account, valid = self.owned(session, task_id, account_id, owner)
            if not valid:
                return
            if error.state:
                account.state, account.error = error.state, str(error)
            retry = error.retryable and task.attempts < 3
            delay = min(120, 10 * 2 ** (task.attempts - 1))
            message = str(error) + (f"；{delay}秒后自动重试（第{task.attempts}/3次）" if retry else "")
            if task.status != "paused":
                task.status = "waiting" if error.state or retry else "failed"
                task.reason = message
            task.available_at = time.time() + delay
            task.owner, task.lease_until, task.updated_at = "", 0, time.time()
            log(session, task.id, message)
            self.release(session, account, owner)

    async def run(self):
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                # Never put browser URLs, cookies or storage state in logs.
                import logging
                logging.getLogger(__name__).error("DOUYIN queue step failed; persisted lease will expire")
            await asyncio.sleep(1)
