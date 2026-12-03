"""Run separately with Playwright's installed Chromium headless shell."""
import sys
import tempfile
import threading
import time
import socket
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from playwright.sync_api import sync_playwright, expect
from app.main import create_app


class StatusFixture:
    def __init__(self, *args):
        pass

    async def status(self):
        return {"code": 0, "data": {"client_list": [{"fresh": True}], **{f"{k}_ready_clients": 1 for k in ("search", "feed", "profile", "comment")}}}

    async def close(self):
        pass


def main():
    with tempfile.TemporaryDirectory(prefix="channels-ui-") as directory:
        app = create_app(data_dir=directory, start_worker=False, bridge_factory=StatusFixture)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(.05)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, **({"executable_path": os.environ["CHROMIUM_EXECUTABLE"]} if os.getenv("CHROMIUM_EXECUTABLE") else {}))
                page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{port}")
                expect(page.locator("#recent-tasks")).to_contain_text("还没有采集任务")
                page.locator("#connection-banner [data-action=new-node]").click()
                page.locator("#node-name").fill("本机测试账号")
                page.locator("#account-label").fill("UI 测试专用")
                page.locator("#node-token").fill("test-secret-not-rendered")
                page.locator("#node-form [type=submit]").click()
                expect(page.locator("#node-dialog")).not_to_be_visible()
                expect(page.locator("#node-list")).to_contain_text("本机测试账号")
                expect(page.locator("#node-list")).to_contain_text("已加密保存")
                assert "test-secret-not-rendered" not in page.locator("#node-list").inner_text()
                page.locator("[data-action=node-edit]").click()
                expect(page.locator("#node-name")).to_have_value("本机测试账号")
                expect(page.locator("#node-url")).to_be_disabled()
                page.locator("#node-dialog [data-close=node-dialog]").first.click()
                page.goto(f"http://127.0.0.1:{port}/#tasks")
                page.locator("#main-create").click()
                page.locator("#task-form label").filter(has_text="视频链接").click()
                expect(page.locator("#max-videos")).to_be_disabled()
                page.locator("#task-target").fill("分享 https://weixin.qq.com/sph/ui-test")
                page.locator("#task-form [type=submit]").click()
                expect(page.locator("#task-dialog")).not_to_be_visible()
                expect(page.locator("#task-list")).to_contain_text("ui-test")
                page.locator("#task-list [data-action=pause]").click()
                expect(page.locator("#task-list")).to_contain_text("已暂停")
                page.locator("#task-list [data-action=resume]").click()
                expect(page.locator("#task-list [data-action=pause]")).to_be_visible()
                page.locator("#task-list [data-action=task-detail]").click()
                expect(page.locator("#task-detail")).to_contain_text("已创建采集任务")
                page.locator("#detail-dialog [data-close]").click()
                page.locator("#task-tabs [data-status=succeeded]").click()
                expect(page.locator("#task-total")).to_have_text("共 0 个任务")
                for name in ("videos", "comments", "overview"):
                    page.goto(f"http://127.0.0.1:{port}/#{name}")
                    expect(page.locator(f"#{name}-page")).to_be_visible()
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile horizontal overflow"
                page.locator("#main-create").click()
                expect(page.locator("#task-dialog")).to_be_visible()
                assert page.locator("#task-dialog").bounding_box()["width"] <= 390
                assert not errors, errors
                browser.close()
                print("Browser smoke passed: account form, task form, pause/resume, logs, filtering, navigation and mobile layout; isolated fixture data only.")
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
