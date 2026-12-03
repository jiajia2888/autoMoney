"""Isolated workbench UI and website-response integration checks, with no live requests."""
import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.main import create_app
from app.kuaishou.browser import Browser
from app.kuaishou.data import normalize_comments, normalize_video, storage_state
from app.kuaishou.models import Comment, Video

ROOT = Path(__file__).resolve().parents[1]


def ui_check():
    with tempfile.TemporaryDirectory(prefix="kuaishou-ui-") as directory:
        app = create_app(data_dir=directory, start_worker=False)
        with app.state.factory.begin() as session:
            session.add(Video(**normalize_video({"photo": {"id": "fixture123", "caption": "浏览器验收作品文案", "viewCount": 20}, "author": {"name": "测试作者"}})))
            session.flush()
            for item in normalize_comments([{"commentId": "c1", "content": "测试一级评论", "subComments": [{"commentId": "r1", "content": "测试回复"}]}], 10, True):
                session.add(Comment(video_id="fixture123", **item))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.1)
            assert server.started
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, **({"executable_path": os.environ["KUAISHOU_BROWSER_EXECUTABLE"]} if os.getenv("KUAISHOU_BROWSER_EXECUTABLE") else {}))
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{port}/kuaishou#accounts")
                expect(page.locator("#page-title")).to_have_text("快手账号池")
                page.locator("#main-create").click()
                page.locator("#account-name").fill("界面测试账号")
                page.locator("#account-save-only").click()
                expect(page.locator("#account-list")).to_contain_text("界面测试账号")
                expect(page.locator("#account-list")).to_contain_text("需登录")
                page.locator('nav a[data-page="tasks"]').click()
                page.locator("#main-create").click()
                page.locator("#task-target").fill("城市漫游")
                page.locator('#task-form [type="submit"]').click()
                expect(page.locator("#task-list")).to_contain_text("城市漫游")
                page.locator('[data-action="pause"]').click()
                expect(page.locator("#task-list")).to_contain_text("已暂停")
                page.locator('[data-action="resume"]').click()
                expect(page.locator('[data-action="pause"]')).to_be_visible()
                page.locator('nav a[data-page="videos"]').click()
                expect(page.locator("#video-list")).to_contain_text("浏览器验收作品文案")
                page.locator('[data-action="video-comments"]').click()
                expect(page.locator("#comment-list")).to_contain_text("测试一级评论")
                expect(page.locator("#comment-list")).to_contain_text("测试回复")
                with page.expect_download() as download:
                    page.locator('[data-export="comments"]').click()
                assert download.value.suggested_filename.endswith(".csv")
                output = ROOT / "test-results/kuaishou"
                output.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(output / "comments.png"), full_page=True)
                page.set_viewport_size({"width": 390, "height": 844})
                page.screenshot(path=str(output / "mobile.png"), full_page=True)
                assert awaitable_overflow_check(page) <= 1
                assert not errors, errors
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def awaitable_overflow_check(page):
    return page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")


async def platform_check():
    large_id = 9876543210987654321
    raw = {"photo": {"id": "fixture123", "caption": "网页响应集成验收", "commentCount": 2}, "author": {"id": "u1", "name": "作者"}}
    responses = {
        "/graphql": {"data": {"visionVideoDetail": raw, "visionSearchPhoto": {"result": 1, "feeds": [raw], "pcursor": "no_more"}}},
        "/rest/v/photo/comment/list": {"result": 1, "rootCommentsV2": [{"comment_id": large_id, "content": "一级", "subCommentsV2": [{"comment_id": large_id + 1, "content": "回复"}]}], "pcursorV2": "no_more"},
    }
    html = '''<html><body><header><a href="/profile/self123"><img alt="快手测试身份"></a></header><main>快手作品页面</main><script>
    fetch('/graphql', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operationName:'visionVideoDetail',variables:{photoId:'fixture123'}})});
    fetch('/rest/v/photo/comment/list', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({photoId:'fixture123'})});
    </script></body></html>'''
    async with Browser(storage_state("passToken=isolated-test-token")) as browser:
        async def route_handler(route):
            path = route.request.url.split("kuaishou.com", 1)[-1].split("?", 1)[0]
            if path in responses:
                await route.fulfill(status=200, content_type="application/json", body=json.dumps(responses[path]))
            elif route.request.is_navigation_request():
                await route.fulfill(status=200, content_type="text/html", body=html)
            else:
                await route.fulfill(status=204, body="")
        await browser.page.route("**/*", route_handler)
        identity = await browser.check()
        assert identity["identity"]["user_id"] == "self123"
        task = SimpleNamespace(kind="keyword", target="咖啡", max_videos=10, max_comments=10, replies=True, download=False)
        discovery = await browser.discover(task)
        assert len(discovery["queue"]) == 1 and discovery["complete"]
        detail = await browser.detail("https://www.kuaishou.com/short-video/fixture123", task, ROOT / "test-results/kuaishou/unused.part")
        assert detail["complete"] and len(detail["comments"]) == 2
        assert detail["comments"][1]["id"] == str(large_id + 1)
        assert detail["comments"][1]["root_id"] == str(large_id)


if __name__ == "__main__":
    ui_check()
    asyncio.run(platform_check())
    print("Kuaishou UI and website-response integration checks passed (isolated fixtures).")
