import asyncio
import time
import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from sqlalchemy import select, update
from app.bridge import BridgeError
from app.db import Comment, Node, Task, Video, Work
from app.worker import Worker, count


def envelope(data):
    return {"code": 0, "data": {"errCode": 0, "data": data}}


def video(identity="v1"):
    return {"id": identity, "objectNonceId": "nonce-" + identity, "objectDesc": {"description": "测试视频文案", "media": []}, "contact": {"username": "author@finder", "nickname": "测试博主"}}


def ready_node(app, client, suffix=""):
    node = client.post("/api/nodes", json={"name": "本机" + suffix, "base_url": "http://127.0.0.1:" + ("2026" if not suffix else "3026"), "token": "node-secret"}).json()
    with app.state.factory.begin() as session:
        row = session.get(Node, node["id"])
        row.state, row.checked_at = "ready", time.time()
        row.capabilities = dict(search=True, feed=True, profile=True, comment=True)
    return node["id"]


class FixtureBridge:
    calls = []
    failure = False

    def __init__(self, *args):
        pass

    async def close(self):
        pass

    async def execute(self, work, task):
        self.calls.append((work.kind, work.cursor, dict(work.payload)))
        if self.failure:
            raise BridgeError("节点暂时离线")
        if work.kind == "discover":
            return envelope({"objectList": [video()], "lastBuffer": "page2" if not work.cursor else ""})
        if work.kind == "detail":
            return envelope({"object": video()})
        if work.kind == "comments":
            return envelope({"commentInfo": [{"commentId": "c1", "content": "一级评论", "expandCommentCount": 2}], "lastBuffer": ""})
        if work.kind == "replies":
            return envelope({"commentInfo": [{"commentId": "r1", "content": "回复1"}, {"commentId": "r2", "content": "回复2"}], "lastBuffer": ""})
        raise AssertionError(work.kind)


async def drain(app, worker, limit=30):
    for _ in range(limit):
        with app.state.factory.begin() as session:
            session.execute(update(Node).values(next_request_at=0, checked_at=time.time()))
            session.execute(update(Work).values(available_at=0))
        if not await worker.tick():
            return
    raise AssertionError("任务没有在预期步骤内结束")


async def test_keyword_video_comments_replies_and_dedup(system):
    app, client = system
    node_id = ready_node(app, client)
    task = client.post("/api/tasks", json={"kind": "keyword", "target": "风景", "node_id": node_id, "max_videos": 10}).json()
    worker = Worker(app.state.factory, app.state.encryption, FixtureBridge)
    await drain(app, worker)
    result = client.get(f'/api/tasks/{task["id"]}').json()
    assert result["status"] == "succeeded", result
    assert result["videos"] == 1 and result["comments"] == 3
    comments = client.get("/api/comments").json()["items"]
    assert {c["root_id"] for c in comments} == {"", "c1"}
    assert client.get("/api/videos").json()["items"][0]["likes"] is None
    assert client.get(f'/api/comments?task_id={task["id"]}').json()["total"] == 3


async def test_comment_budget_includes_replies(system):
    app, client = system
    ready_node(app, client)
    task = client.post("/api/tasks", json={"kind": "url", "target": "https://weixin.qq.com/sph/abc", "max_comments": 2}).json()
    await drain(app, Worker(app.state.factory, app.state.encryption, FixtureBridge))
    assert client.get(f'/api/tasks/{task["id"]}').json()["comments"] == 2


async def test_offline_retry_keeps_committed_video_and_resumes(system):
    app, client = system
    ready_node(app, client)
    task = client.post("/api/tasks", json={"kind": "url", "target": "https://weixin.qq.com/sph/abc"}).json()
    worker = Worker(app.state.factory, app.state.encryption, FixtureBridge)
    await worker.tick()
    with app.state.factory.begin() as session:
        session.execute(update(Node).values(next_request_at=0))
    class FailingBridge(FixtureBridge):
        failure = True
    worker.bridge_factory = FailingBridge
    await worker.tick()
    partial = client.get(f'/api/tasks/{task["id"]}').json()
    assert partial["status"] == "waiting" and partial["videos"] == 1
    worker.bridge_factory = FixtureBridge
    await drain(app, worker)
    assert client.get(f'/api/tasks/{task["id"]}').json()["status"] == "succeeded"


async def test_node_lease_prevents_competing_workers_and_fences_expired_reply(system):
    app, client = system
    node_id = ready_node(app, client)
    for value in ("a", "b"):
        client.post("/api/tasks", json={"kind": "keyword", "target": value})
    worker1 = Worker(app.state.factory, app.state.encryption, FixtureBridge)
    worker2 = Worker(app.state.factory, app.state.encryption, FixtureBridge)
    first = worker1.claim()
    assert first and worker2.claim() is None
    work, task, node, owner = first
    with app.state.factory.begin() as session:
        session.execute(update(Node).where(Node.id == node_id).values(lease_until=time.time() - 1))
        session.execute(update(Work).where(Work.id == work.id).values(lease_until=time.time() - 1))
    replacement = worker2.claim()
    assert replacement and replacement[3] != owner
    worker1.finish(work.id, node.id, owner, envelope({"objectList": [video("stale")]}))
    with app.state.factory() as session:
        assert session.get(Video, "stale") is None
        assert session.get(Node, node_id).lease_owner == replacement[3]


async def test_pause_during_request_saves_page_but_stops_next_request(system):
    app, client = system
    ready_node(app, client)
    task = client.post("/api/tasks", json={"kind": "url", "target": "https://weixin.qq.com/sph/abc"}).json()
    worker = Worker(app.state.factory, app.state.encryption, FixtureBridge)
    work, _, node, owner = worker.claim()
    assert client.post(f'/api/tasks/{task["id"]}/pause').status_code == 200
    worker.finish(work.id, node.id, owner, envelope({"object": video()}))
    assert worker.claim() is None
    assert client.get(f'/api/tasks/{task["id"]}').json()["status"] == "paused"
    assert client.post(f'/api/tasks/{task["id"]}/resume').status_code == 200
    await drain(app, worker)
    assert client.get(f'/api/tasks/{task["id"]}').json()["status"] == "succeeded"


async def test_repeating_cursor_keeps_details_and_marks_partial(system):
    app, client = system
    ready_node(app, client)
    task = client.post("/api/tasks", json={"kind": "keyword", "target": "风景", "max_comments": 0}).json()
    class LoopBridge(FixtureBridge):
        async def execute(self, work, task):
            if work.kind == "discover":
                return envelope({"objectList": [video()], "lastBuffer": "loop"})
            return await super().execute(work, task)
    await drain(app, Worker(app.state.factory, app.state.encryption, LoopBridge))
    result = client.get(f'/api/tasks/{task["id"]}').json()
    assert result["status"] == "partial" and result["videos"] == 1
    assert result["steps_done"] == result["steps_total"]


async def test_second_task_on_same_video_has_its_own_result_links(system):
    app, client = system
    ready_node(app, client)
    worker = Worker(app.state.factory, app.state.encryption, FixtureBridge)
    for _ in range(2):
        task = client.post("/api/tasks", json={"kind": "url", "target": "https://weixin.qq.com/sph/abc"}).json()
        await drain(app, worker)
        assert client.get(f'/api/tasks/{task["id"]}').json()["comments"] == 3
    assert client.get("/api/comments").json()["total"] == 3


def test_simultaneous_claims_have_only_one_winner(system):
    app, client = system
    ready_node(app, client)
    for value in ("a", "b"):
        client.post("/api/tasks", json={"kind": "keyword", "target": value})
    barrier = Barrier(2)
    def claim():
        barrier.wait(timeout=5)
        return Worker(app.state.factory, app.state.encryption, FixtureBridge).claim()
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [future.result(timeout=10) for future in [executor.submit(claim), executor.submit(claim)]]
    assert sum(item is not None for item in results) == 1


async def test_different_nodes_execute_in_parallel(system):
    app, client = system
    for suffix in ("", "2"):
        node_id = ready_node(app, client, suffix)
        client.post("/api/tasks", json={"kind": "url", "target": "https://weixin.qq.com/sph/abc", "node_id": node_id, "max_comments": 0})
    entered = []
    gate = asyncio.Event()
    class ConcurrentBridge(FixtureBridge):
        async def execute(self, work, task):
            entered.append(task.node_id)
            if len(entered) == 2:
                gate.set()
            await asyncio.wait_for(gate.wait(), timeout=2)
            return envelope({"object": video(task.node_id)})
    worker = Worker(app.state.factory, app.state.encryption, ConcurrentBridge)
    assert await asyncio.gather(worker.tick(), worker.tick()) == [True, True]
    assert len(set(entered)) == 2
    assert client.get("/api/videos").json()["total"] == 2


async def test_download_work_commits_file_and_api_serves_it(system, tmp_path):
    app, client = system
    ready_node(app, client)
    task = client.post("/api/tasks", json={"kind": "url", "target": "https://weixin.qq.com/sph/abc", "download": True, "max_comments": 0}).json()
    data = b"\x00\x00\x00\x18ftypmp42" + b"test-media"
    class DownloadBridge(FixtureBridge):
        async def download(self, payload, destination):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            return {"temporary_path": str(destination), "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    worker = app.state.worker
    worker.bridge_factory = DownloadBridge
    await drain(app, worker)
    assert client.get(f'/api/tasks/{task["id"]}').json()["status"] == "succeeded"
    assert client.get("/api/videos").json()["items"][0]["download_state"] == "saved"
    assert client.get("/api/videos/v1/file").content == data
    assert not list(worker.media_dir.glob("*.part"))


async def test_reaching_comment_limit_skips_already_queued_reply_requests(system):
    app, client = system
    ready_node(app, client)
    task = client.post("/api/tasks", json={"kind":"url", "target":"https://weixin.qq.com/sph/abc", "max_comments":2}).json()
    class BudgetBridge(FixtureBridge):
        async def execute(self, work, task):
            if work.kind == "comments":
                return envelope({"commentInfo": [{"commentId":str(i), "content":"评论", "expandCommentCount":3} for i in range(1,4)]})
            assert work.kind != "replies", "The budget is full; no additional platform requests should be sent"
            return await super().execute(work, task)
    await drain(app, Worker(app.state.factory, app.state.encryption, BudgetBridge))
    result = client.get(f'/api/tasks/{task["id"]}').json()
    assert result["status"] == "succeeded" and result["comments"] == 2
    assert result["steps_done"] == result["steps_total"]


def test_node_cooldown_is_queued_instead_of_waiting_for_connection(system):
    app, client = system
    node_id = ready_node(app, client)
    task = client.post("/api/tasks", json={"kind":"keyword", "target":"风景"}).json()
    with app.state.factory.begin() as session:
        session.get(Node,node_id).next_request_at = time.time()+30
    assert app.state.worker.claim() is None
    result = client.get(f'/api/tasks/{task["id"]}').json()
    assert result["status"] == "queued" and "请求间隔" in result["reason"]

