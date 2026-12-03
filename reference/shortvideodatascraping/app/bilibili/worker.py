from __future__ import annotations

import asyncio
import copy
import json
import logging
import time
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import func, select, update

from .client import Client
from .data import BV, BiliError, normalize_comment, normalize_video
from .models import Account, Comment, Log, Task, TaskComment, TaskVideo, Video


def uid():
    return str(uuid4())


def lock_sqlite(session):
    if session.bind.dialect.name == "sqlite":
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")


def total(session, model, *conditions):
    return session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


def log(session, task_id, message):
    session.add(Log(id=uid(), task_id=task_id, message=message, created_at=time.time()))


class Worker:
    def __init__(self, factory, encryption, directory, client_factory=Client):
        self.factory, self.encryption, self.directory = factory, encryption, Path(directory)
        self.client_factory = client_factory

    def encode(self, state):
        return self.encryption.encrypt(json.dumps(state).encode()).decode()

    def decode(self, account):
        return json.loads(self.encryption.decrypt(account.secret.encode())) if account.secret else {}

    def release(self, session, account, owner):
        session.execute(update(Account).where(Account.id == account.id, Account.owner == owner).values(owner="", lease_until=0, next_at=time.time() + account.interval))

    def claim(self):
        now = time.time()
        with self.factory.begin() as session:
            lock_sqlite(session)
            tasks = session.scalars(select(Task).where(Task.status.in_(["queued", "waiting", "running"]), Task.lease_until < now, Task.available_at <= now).order_by(Task.updated_at)).all()
            for task in tasks:
                query = select(Account).where(Account.enabled.is_(True), Account.state == "ready", Account.lease_until < now, Account.next_at <= now)
                if task.account_id:
                    query = query.where(Account.id == task.account_id)
                account = session.scalar(query.order_by(Account.next_at).limit(1))
                if not account:
                    task.status, task.reason = "waiting", "等待可用 B 站账号或账号请求间隔"
                    continue
                owner = uid()
                if session.execute(update(Account).where(Account.id == account.id, Account.lease_until < now, Account.state == "ready", Account.enabled.is_(True)).values(owner=owner, lease_until=now + 240)).rowcount != 1:
                    continue
                if session.execute(update(Task).where(Task.id == task.id, Task.lease_until < now, Task.status.in_(["queued", "waiting", "running"])).values(owner=owner, lease_until=now + 240, account_id=account.id, status="running", reason="正在读取 B 站数据", attempts=Task.attempts + 1, updated_at=now)).rowcount != 1:
                    self.release(session, account, owner)
                    continue
                session.expire_all()
                return session.get(Task, task.id), session.get(Account, account.id), owner
        return None

    def owned(self, session, task_id, account_id, owner):
        task = session.scalar(select(Task).where(Task.id == task_id).with_for_update())
        account = session.scalar(select(Account).where(Account.id == account_id).with_for_update())
        return task, account, bool(task and account and task.owner == owner == account.owner and min(task.lease_until, account.lease_until) > time.time())

    async def execute(self, task, account, temporary):
        cp = task.checkpoint or {}
        phase = cp.get("phase", "discover")
        async with self.client_factory(self.decode(account), interval=account.interval) as client:
            if phase == "discover":
                result = {"ids": [task.target], "end": True} if task.kind == "url" else await client.discover(task.kind, task.target, cp.get("page", 1))
            elif phase == "detail":
                value = cp["queue"][0]
                result = await client.detail(value if value.startswith("https://") else "https://www.bilibili.com/video/" + value)
            elif phase in ("comments", "replies"):
                identity = await client.check()
                if identity["user_id"] != account.user_id:
                    raise BiliError("当前登录身份与任务绑定账号不一致，请重新登录", state="needs_login")
                try:
                    result = await client.comments(cp["aid"], cp.get("cursor", "")) if phase == "comments" else await client.replies(cp["aid"], cp["roots"][0]["id"], cp["roots"][0]["page"])
                except BiliError as error:
                    if error.state != "comments_unavailable":
                        raise
                    result = {"unavailable": str(error)}
            elif phase == "download":
                if not cp.get("cid"):
                    result = {"media": {"state": "failed", "error": "指定分 P 不存在或没有可用 CID"}}
                else:
                    try:
                        result = {"media": await client.download(cp["current"], cp["cid"], temporary)}
                    except (BiliError, httpx.HTTPError) as error:
                        if isinstance(error, BiliError) and (error.state in ("needs_login", "blocked") or error.retryable):
                            raise
                        result = {"media": {"state": "failed", "error": str(error) if isinstance(error, BiliError) else "媒体下载网络异常"}}
            else:
                raise BiliError("任务进度无效，请检查数据库")
            return result, client.state()

    @staticmethod
    def mark_partial(cp, message):
        cp["partial"] = True
        cp["notes"] = list(dict.fromkeys(cp.get("notes", []) + [message]))[-20:]

    @staticmethod
    def advance(cp, task):
        if task.download:
            cp["phase"] = "download"
        else:
            Worker.next_video(cp)

    @staticmethod
    def next_video(cp):
        cp["done"] = list(dict.fromkeys(cp.get("done", []) + [cp["current"]]))
        cp["queue"] = cp["queue"][1:]
        cp["phase"] = "detail"
        for key in ("current", "aid", "cid", "roots", "cursor", "cursors", "comment_end", "reply_seen"):
            cp.pop(key, None)

    def save_comments(self, session, task, cp, items, root=""):
        remaining = task.max_comments - total(session, TaskComment, TaskComment.task_id == task.id, TaskComment.video_id == cp["current"])
        added = 0
        for raw in items:
            values = normalize_comment(raw, root)
            key = (task.id, cp["current"], values["id"])
            linked = session.get(TaskComment, key)
            if not linked and added >= remaining:
                break
            comment = session.get(Comment, (cp["current"], values["id"]))
            if comment:
                for name, value in values.items():
                    setattr(comment, name, value)
            else:
                session.add(Comment(video_id=cp["current"], **values))
            session.flush()
            if not linked:
                session.add(TaskComment(task_id=task.id, video_id=cp["current"], comment_id=values["id"]))
                added += 1
            session.flush()
        return added, total(session, TaskComment, TaskComment.task_id == task.id, TaskComment.video_id == cp["current"]) >= task.max_comments

    def finish(self, task_id, account_id, owner, result, state):
        with self.factory.begin() as session:
            lock_sqlite(session)
            task, account, valid = self.owned(session, task_id, account_id, owner)
            if not valid:
                return False
            cp = copy.deepcopy(task.checkpoint or {})
            phase = cp.get("phase", "discover")
            message = ""
            if phase == "discover":
                queue = cp.get("queue", [])
                before = len(queue)
                for value in result["ids"]:
                    if value not in queue and (task.kind == "url" or BV.fullmatch(value)):
                        queue.append(value)
                cp["queue"] = queue[:task.max_videos]
                end = result["end"] or len(queue) >= task.max_videos
                if not end and len(queue) == before:
                    self.mark_partial(cp, "作品列表分页没有新增视频，停止重复读取")
                    end = True
                cp["phase"], cp["page"] = ("detail" if end else "discover"), cp.get("page", 1) + 1
                message = f"已发现 {len(cp['queue'])} 条视频"
            elif phase == "detail":
                values = normalize_video(result["video"])
                video = session.get(Video, values["id"])
                if video:
                    for name, value in values.items():
                        setattr(video, name, value)
                else:
                    video = Video(**values)
                    session.add(video)
                session.flush()
                if not session.get(TaskVideo, (task.id, video.id)):
                    session.add(TaskVideo(task_id=task.id, video_id=video.id))
                part = next((p for p in video.parts if p["page"] == result["part"]), {})
                cp.update(current=video.id, aid=video.aid, cid=part.get("cid", ""), roots=[], cursor="", cursors=[], comment_end=False)
                cp["phase"] = "comments"
                if not task.max_comments:
                    self.advance(cp, task)
                message = f"已保存视频 {video.id} 及简介"
            elif phase in ("comments", "replies"):
                if result.get("unavailable"):
                    self.mark_partial(cp, result["unavailable"])
                    self.advance(cp, task)
                    message = result["unavailable"]
                else:
                    root = cp["roots"][0]["id"] if phase == "replies" else ""
                    items = result.get("replies") or []
                    # Pinned comments may be returned outside the regular page.
                    if phase == "comments":
                        top = result.get("top_replies") or []
                        items = top + items
                    added, full = self.save_comments(session, task, cp, items, root)
                    if phase == "comments":
                        cursor = result.get("cursor") or {}
                        if "is_end" not in cursor:
                            raise BiliError("评论接口缺少分页结束标记，保留进度等待重试", retryable=True)
                        offset = (cursor.get("pagination_reply") or {}).get("next_offset", "")
                        if not isinstance(offset, str):
                            offset = json.dumps(offset, separators=(",", ":"))
                        cp["comment_end"] = bool(cursor["is_end"])
                        if not cp["comment_end"] and (not offset or offset in cp.get("cursors", [])):
                            self.mark_partial(cp, "评论分页游标重复或缺失")
                            cp["comment_end"] = True
                        cp["cursor"] = offset
                        cp["cursors"] = cp.get("cursors", []) + [offset]
                        visited = set(cp.get("reply_seen", []))
                        cp["roots"] = [{"id": str(i.get("rpid_str") or i.get("rpid")), "page": 1} for i in items if (i.get("rcount") or 0) > 0 and str(i.get("rpid_str") or i.get("rpid")) not in visited] if task.replies else []
                        cp["roots"] = list({r["id"]: r for r in cp["roots"]}.values())
                    else:
                        page = result.get("page") or {}
                        current = cp["roots"][0]
                        count, size, num = page.get("count"), page.get("size"), page.get("num")
                        if not isinstance(count, int) or not isinstance(size, int) or not isinstance(num, int) or num != current["page"] or size <= 0:
                            raise BiliError("楼中楼分页信息无效，可能需要重新登录", state="needs_login")
                        end = num * size >= count
                        if not end and not added:
                            self.mark_partial(cp, "楼中楼分页没有新增评论")
                            end = True
                        if end:
                            cp["reply_seen"] = cp.get("reply_seen", []) + [current["id"]]
                            cp["roots"] = cp["roots"][1:]
                        else:
                            current["page"] += 1
                    if full or (cp["comment_end"] and not cp["roots"]):
                        self.advance(cp, task)
                    else:
                        cp["phase"] = "replies" if cp["roots"] else "comments"
                    message = f"已保存 {added} 条{'楼中楼' if root else '一级'}评论"
            elif phase == "download":
                media = result["media"]
                if media["state"] == "saved":
                    source = Path(media["path"]).resolve()
                    if not source.is_relative_to(self.directory.resolve()) or source.suffix != ".part" or not source.is_file():
                        raise BiliError("视频临时文件路径无效")
                    destination = self.directory / f"{cp['current']}.{cp['cid']}.{media['sha256']}.mp4"
                    source.replace(destination)
                    media = {**media, "path": str(destination.resolve())}
                else:
                    self.mark_partial(cp, media["error"])
                session.get(Video, cp["current"]).media = media
                self.next_video(cp)
                message = "视频文件已保存" if media["state"] == "saved" else media["error"]
            task.checkpoint, task.owner, task.lease_until, task.attempts = cp, "", 0, 0
            task.updated_at, task.available_at = time.time(), 0
            account.secret = self.encode(state)
            if task.status != "paused":
                if cp.get("phase") == "detail" and not cp.get("queue"):
                    task.status = "partial" if cp.get("partial") else "succeeded"
                    task.reason = "；".join(cp.get("notes", [])) or "已处理当前可见范围或达到设置上限"
                else:
                    task.status, task.reason = "queued", message
            log(session, task.id, message)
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
            delay = min(120, 10 * 2 ** max(0, task.attempts - 1))
            if task.status != "paused":
                task.status = "waiting" if retry or error.state else "failed"
                task.reason = str(error) + (f"；{delay} 秒后自动重试" if retry else "")
            task.owner, task.lease_until, task.available_at, task.updated_at = "", 0, time.time() + delay, time.time()
            log(session, task.id, str(error))
            self.release(session, account, owner)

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
            raise
        except Exception as exc:
            error = exc if isinstance(exc, BiliError) else BiliError("B 站采集步骤异常，请检查网络后重试", retryable=True)
            self.fail(task.id, account.id, owner, error)
        finally:
            temporary.unlink(missing_ok=True)
        return True

    async def run(self):
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.getLogger(__name__).error("Bilibili queue step failed; persisted lease will expire")
            await asyncio.sleep(1)
