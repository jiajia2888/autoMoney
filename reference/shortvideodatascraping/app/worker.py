from __future__ import annotations

import asyncio
import logging
import time
import hashlib
import os
from pathlib import Path
from uuid import uuid4
from sqlalchemy import func, select, update
from .bridge import Bridge, BridgeError, page, readiness, unwrap, video_detail
from .db import Comment, Log, Node, Task, TaskComment, TaskVideo, Video, Work


def uid():
    return str(uuid4())


def count(session, model, *conditions):
    return session.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


def add_work(session, task_id, kind, subject="", cursor="", payload=None):
    exists = session.scalar(select(Work.id).where(Work.task_id == task_id, Work.kind == kind, Work.subject == subject, Work.cursor == cursor))
    if exists:
        return False
    session.add(Work(id=uid(), task_id=task_id, kind=kind, subject=subject, cursor=cursor, cursor_hash=hashlib.sha256(cursor.encode()).hexdigest(), payload=payload or {}, created_at=time.time()))
    session.flush()
    return True


def log(session, task_id, message, level="info"):
    session.add(Log(id=uid(), task_id=task_id, message=message, level=level, created_at=time.time()))


def normalized_video(raw):
    description = raw.get("objectDesc") or {}
    contact = raw.get("contact") or {}
    media = description.get("media") or []
    return dict(id=str(raw["id"]), nonce_id=str(raw.get("objectNonceId") or ""), description=str(description.get("description") or ""),
                author_id=str(contact.get("username") or ""), author=str(contact.get("nickname") or ""), published_at=str(raw.get("createtime") or ""),
                cover=str((media[0].get("coverUrl") or media[0].get("thumbUrl") or "") if media else ""),
                likes=raw.get("likeCount"), comment_count=raw.get("commentCount"), raw=raw, collected_at=time.time())


class Worker:
    """Each request owns a fenced lease (120s; media transfers 240s).

    Work and its successors commit together. Replaying an expired request is safe:
    all persisted content and work keys are idempotent. One lease per bridge node
    prevents competing workers from interleaving a stateful WeChat session.
    """
    def __init__(self, factory, encryption, bridge_factory=Bridge, media_dir=None):
        self.factory, self.encryption, self.bridge_factory = factory, encryption, bridge_factory
        self.stop = asyncio.Event()
        self.media_dir = Path(media_dir or "data/media").resolve()

    def bridge(self, node):
        token = self.encryption.decrypt(node.secret.encode()).decode() if node.secret else ""
        return self.bridge_factory(node.base_url, token)

    async def check_node(self, node_id):
        with self.factory() as session:
            node = session.get(Node, node_id)
            if not node:
                return
        client = None
        try:
            client = self.bridge(node)
            state, capabilities, error = readiness(await client.status())
        except Exception as exc:
            state, capabilities = "offline", {}
            error = str(exc) if isinstance(exc, BridgeError) else "节点检测失败，请检查访问令牌和节点配置"
        finally:
            if client:
                await client.close()
        with self.factory.begin() as session:
            session.execute(update(Node).where(Node.id == node_id).values(state=state, capabilities=capabilities, last_error=error, checked_at=time.time()))

    def claim(self):
        now = time.time()
        with self.factory.begin() as session:
            if session.bind.dialect.name == "sqlite":
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            # Recover only expired work. Never reset another live worker on startup.
            session.execute(update(Work).where(Work.status == "running", Work.lease_until < now).values(status="pending", owner=""))
            tasks = session.scalars(select(Task).where(Task.status.in_(["queued", "running", "waiting"])).order_by(Task.updated_at)).all()
            for task in tasks:
                work = session.scalar(select(Work).where(Work.task_id == task.id, Work.status == "pending", Work.available_at <= now).order_by(Work.created_at).limit(1))
                if not work:
                    continue
                needed = {"discover": "search" if task.kind == "keyword" else "feed", "detail": "profile", "comments": "comment", "replies": "comment", "download": "profile"}[work.kind]
                nodes_query = select(Node).where(Node.enabled.is_(True), Node.state == "ready", Node.checked_at > now - 45)
                if task.node_id:
                    nodes_query = nodes_query.where(Node.id == task.node_id)
                nodes = session.scalars(nodes_query.order_by(Node.next_request_at)).all()
                capable = [n for n in nodes if n.capabilities.get(needed)]
                node = next((n for n in capable if n.lease_until < now and n.next_request_at <= now), None)
                if not node:
                    if not count(session, Work, Work.task_id == task.id, Work.status == "running"):
                        if capable:
                            task.status = "queued"
                            task.reason = "账号节点忙碌，等待调度" if all(n.lease_until >= now for n in capable) else "按账号请求间隔等待下一次采集"
                        else:
                            task.status, task.reason = "waiting", "等待可用微信会话；可在账号池检测节点"
                    continue
                owner = uid()
                lease_until = now + (240 if work.kind == "download" else 120)
                locked = session.execute(update(Node).where(Node.id == node.id, Node.lease_until < now, Node.enabled.is_(True)).values(lease_owner=owner, lease_until=lease_until))
                if locked.rowcount != 1:
                    continue
                pinned = session.execute(update(Task).where(Task.id == task.id, Task.status.in_(["queued", "running", "waiting"]), (Task.node_id.is_(None) | (Task.node_id == node.id))).values(node_id=node.id, status="running", reason="正在采集", updated_at=now))
                claimed = session.execute(update(Work).where(Work.id == work.id, Work.status == "pending").values(status="running", owner=owner, lease_until=lease_until, attempts=Work.attempts + 1)) if pinned.rowcount else None
                if not claimed or claimed.rowcount != 1:
                    session.execute(update(Node).where(Node.id == node.id, Node.lease_owner == owner).values(lease_owner="", lease_until=0))
                    continue
                session.flush()
                session.expire_all()
                return session.get(Work, work.id), session.get(Task, task.id), session.get(Node, node.id), owner
        return None

    async def tick(self):
        claimed = self.claim()
        if not claimed:
            return False
        work, task, node, owner = claimed
        client = None
        try:
            client = self.bridge(node)
            if work.kind == "download":
                name = hashlib.sha256(work.subject.encode()).hexdigest()
                destination = self.media_dir / f"{name}.{owner}.part"
                response = await asyncio.wait_for(client.download(work.payload, destination), timeout=180)
            else:
                response = await client.execute(work, task)
            self.finish(work.id, node.id, owner, response)
        except Exception as exc:
            error = exc if isinstance(exc, BridgeError) else BridgeError("视频传输超时，将从当前步骤重试" if isinstance(exc, asyncio.TimeoutError) else "处理节点数据失败，请检查响应格式和服务日志", isinstance(exc, asyncio.TimeoutError))
            if not isinstance(exc, BridgeError):
                logging.getLogger(__name__).exception("work processing failed: %s", work.id)
            self.fail(work.id, node.id, owner, error)
        finally:
            if client:
                await client.close()
        return True

    def release(self, session, node_id, owner):
        node = session.get(Node, node_id)
        session.execute(update(Node).where(Node.id == node_id, Node.lease_owner == owner).values(lease_owner="", lease_until=0, next_request_at=time.time() + node.interval))

    def fail(self, work_id, node_id, owner, error):
        with self.factory.begin() as session:
            work = session.get(Work, work_id)
            node = session.get(Node, node_id)
            if not work or work.owner != owner or node.lease_owner != owner or work.lease_until < time.time():
                return
            task = session.get(Task, work.task_id)
            retry = error.retryable and work.attempts < 5
            work.status = "pending" if retry else "failed"
            work.error = str(error)
            work.owner = ""
            delay = min(300, 5 * 2 ** (work.attempts - 1))
            work.available_at = time.time() + delay
            if task.status != "paused":
                task.status = "waiting" if retry else "failed"
                task.reason = str(error) + (f"；{delay}秒后重试" if retry else "；可修复后重试")
            task.updated_at = time.time()
            log(session, task.id, task.reason, "warning" if retry else "error")
            if work.kind == "download":
                video = session.get(Video, work.subject)
                video.download_state, video.download_error = ("retrying" if retry else "failed"), str(error)
            self.release(session, node_id, owner)

    def save_video(self, session, task, raw, detailed=False):
        if not isinstance(raw, dict) or not raw.get("id"):
            raise BridgeError("视频记录缺少作品ID，无法安全保存", False)
        video_id = str(raw["id"])
        link = session.get(TaskVideo, (task.id, video_id))
        if not link and count(session, TaskVideo, TaskVideo.task_id == task.id) >= task.max_videos:
            task.completion_note = "已达到视频数量上限"
            return None
        video = session.get(Video, video_id)
        if not video:
            video = Video(**normalized_video(raw))
            session.add(video)
            session.flush()
        elif detailed:
            for key, value in normalized_video(raw).items():
                setattr(video, key, value)
        if not link:
            session.add(TaskVideo(task_id=task.id, video_id=video_id))
            session.flush()
        if not detailed:
            add_work(session, task.id, "detail", video_id, payload={"object_id": video_id, "nonce_id": video.nonce_id})
        else:
            if task.max_comments:
                if not video.nonce_id:
                    raise BridgeError("视频详情缺少nonce，无法读取评论；请重新打开该视频", False)
                add_work(session, task.id, "comments", video_id, payload={"object_id": video_id, "nonce_id": video.nonce_id})
            if task.download:
                # Download is delegated to wx_channel, which handles the media format.
                add_work(session, task.id, "download", video_id, payload={"object_id": video_id, "nonce_id": video.nonce_id})
                video.download_state = "queued"
        return video

    def save_comment(self, session, task, video_id, raw, root=""):
        comment_id = str(raw.get("commentId") or "")
        if not comment_id:
            raise BridgeError("评论缺少ID，无法去重保存", False)
        if session.get(TaskComment, (task.id, video_id, comment_id)):
            return False
        if count(session, TaskComment, TaskComment.task_id == task.id, TaskComment.video_id == video_id) >= task.max_comments:
            task.completion_note = "已达到评论数量上限（含回复）"
            return False
        existing = session.get(Comment, (video_id, comment_id))
        values = dict(parent_id=str(raw.get("replyCommentId") or root), root_id=root,
                      nickname=str(raw.get("nickname") or ""), content=str(raw.get("content") or ""),
                      published_at=str(raw.get("createtime") or ""), likes=raw.get("likeCount"), raw=raw, collected_at=time.time())
        if existing:
            for key, value in values.items():
                setattr(existing, key, value)
        else:
            session.add(Comment(id=comment_id, video_id=video_id, **values))
        session.add(TaskComment(task_id=task.id, video_id=video_id, comment_id=comment_id))
        session.flush()
        return True

    def finish(self, work_id, node_id, owner, response):
        with self.factory.begin() as session:
            work = session.get(Work, work_id)
            node = session.get(Node, node_id)
            if not work or work.owner != owner or node.lease_owner != owner or work.lease_until < time.time():
                if response.get("temporary_path"):
                    Path(response["temporary_path"]).unlink(missing_ok=True)
                return  # Fenced: a late reply cannot overwrite the replacement worker.
            task = session.get(Task, work.task_id)
            if work.kind == "discover":
                items, cursor = page(response, ("objectList", "object"))
                for item in items:
                    self.save_video(session, task, item)
                under_limit = count(session, TaskVideo, TaskVideo.task_id == task.id) < task.max_videos
                if cursor and under_limit:
                    if not add_work(session, task.id, "discover", cursor=cursor):
                        task.completion_note = "分页游标重复，已保留现有结果，请检查节点"
                        task.incomplete = True
                elif cursor:
                    task.completion_note = "已达到视频数量上限"
            elif work.kind == "detail":
                raw = video_detail(response)
                if work.subject and str(raw["id"]) != work.subject:
                    raise BridgeError("节点返回了其他视频的详情，已停止保存，请检查当前页面", False)
                self.save_video(session, task, raw, detailed=True)
            elif work.kind in ("comments", "replies"):
                items, cursor = page(response, ("commentInfo",))
                root = work.payload.get("comment_id", "")
                video_id = str(work.payload["object_id"])
                for item in items:
                    self.save_comment(session, task, video_id, item, root)
                    if task.replies and not root and (item.get("expandCommentCount") or item.get("continueFlag") or item.get("levelTwoComment")):
                        for reply in item.get("levelTwoComment") or []:
                            self.save_comment(session, task, video_id, reply, str(item["commentId"]))
                        if count(session, TaskComment, TaskComment.task_id == task.id, TaskComment.video_id == video_id) < task.max_comments:
                            add_work(session, task.id, "replies", video_id + ":" + str(item["commentId"]), payload={"object_id": video_id, "comment_id": str(item["commentId"])})
                below = count(session, TaskComment, TaskComment.task_id == task.id, TaskComment.video_id == video_id) < task.max_comments
                if not below:
                    task.completion_note = "已达到评论数量上限（含回复）"
                    skipped = session.execute(update(Work).where(Work.task_id == task.id, Work.status == "pending", Work.kind.in_(["comments", "replies"]), Work.payload["object_id"].as_string() == video_id).values(status="done").execution_options(synchronize_session=False)).rowcount
                    if skipped:
                        log(session, task.id, f"评论上限已达到，跳过{skipped}个待执行评论请求")
                if cursor and below:
                    if not add_work(session, task.id, work.kind, work.subject, cursor, work.payload):
                        task.incomplete, task.completion_note = True, "评论分页游标重复，已保留现有结果"
                elif cursor:
                    task.completion_note = "已达到评论数量上限（含回复）"
            elif work.kind == "download":
                video = session.get(Video, work.subject)
                destination = self.media_dir / (hashlib.sha256(work.subject.encode()).hexdigest() + ".mp4")
                Path(response["temporary_path"]).replace(destination)
                video.download_state, video.download_error = "saved", ""
                video.download_result = {"path": str(destination), "size": response["size"], "sha256": response["sha256"]}
            work.status, work.error, work.owner = "done", "", ""
            session.flush()
            pending = count(session, Work, Work.task_id == task.id, Work.status.in_(["pending", "running"]))
            if not pending and task.status not in ("paused", "failed"):
                task.status = "partial" if task.incomplete else "succeeded"
                task.reason = task.completion_note or "平台返回结束；结果为当前会话可见范围"
            task.updated_at = time.time()
            log(session, task.id, {"discover": "已保存一页作品及分页进度", "detail": "已保存作品详情与文案", "comments": "已保存一页评论", "replies": "已保存一页评论回复", "download": "视频已下载并通过MP4文件检查"}[work.kind])
            self.release(session, node_id, owner)

    async def wait(self, seconds):
        try:
            await asyncio.wait_for(self.stop.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    async def monitor(self):
        while not self.stop.is_set():
            try:
                with self.factory() as session:
                    node_ids = session.scalars(select(Node.id).where(Node.enabled.is_(True))).all()
                # Limit connection checks separately from long collection requests.
                semaphore = asyncio.Semaphore(16)
                async def check(identity):
                    async with semaphore:
                        await self.check_node(identity)
                await asyncio.gather(*(check(n) for n in node_ids))
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.getLogger(__name__).exception("node monitor failed")
            await self.wait(20)

    async def consume(self):
        while not self.stop.is_set():
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.getLogger(__name__).exception("worker tick failed")
            await self.wait(1)

    async def run(self):
        concurrency = max(1, min(32, int(os.getenv("CHANNELS_CONCURRENCY", "4"))))
        runners = [asyncio.create_task(self.monitor())] + [asyncio.create_task(self.consume()) for _ in range(concurrency)]
        try:
            await asyncio.gather(*runners)
        finally:
            for runner in runners:
                runner.cancel()
            await asyncio.gather(*runners, return_exceptions=True)
