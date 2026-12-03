"""Audit every workspace page and shared UX against an isolated local database."""
import os
import re
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.main import create_app


PAGES = {
    "/": ["overview", "tasks", "nodes", "videos", "comments"],
    "/xhs": ["tasks", "accounts", "notes", "comments", "outbox", "messages"],
    "/douyin": ["tasks", "accounts", "videos", "comments"],
    "/kuaishou": ["tasks", "accounts", "videos", "comments"],
    "/bilibili": ["overview", "tasks", "accounts", "videos", "comments"],
}


def main():
    previous_token = os.environ.get("CHANNELS_ADMIN_TOKEN")
    os.environ["CHANNELS_ADMIN_TOKEN"] = "ui-smoke-token"
    try:
        with tempfile.TemporaryDirectory(prefix="workbench-ui-audit-") as directory:
            app = create_app(data_dir=directory, start_worker=False)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            origin = f"http://127.0.0.1:{port}"
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(.1)
                assert server.started
                output = Path("test-results/workbench-ui")
                output.mkdir(parents=True, exist_ok=True)
                with sync_playwright() as playwright:
                    chrome = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
                    browser = playwright.chromium.launch(headless=True, **({"executable_path": str(chrome)} if chrome.is_file() else {}))
                    try:
                        page = browser.new_page(viewport={"width": 1440, "height": 1000})
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(origin)
                        expect(page.locator("#login-key")).to_be_visible()
                        page.locator("#login-key").fill("wrong-token")
                        page.locator("#login-form button").click()
                        expect(page.locator("#login-error")).to_contain_text("Key 无效")
                        page.locator("#login-key").fill("ui-smoke-token")
                        page.locator("#login-form button").click()
                        expect(page.locator("#updated-at")).to_contain_text("最近更新")

                        common_style = None
                        for width in (1440, 390):
                            page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
                            for platform, sections in PAGES.items():
                                slug = platform.strip("/") or "channels"
                                for section in sections:
                                    page.goto(origin + platform + "#" + section)
                                    expect(page.locator("#updated-at")).to_contain_text("最近更新")
                                    expect(page.locator(".sidebar nav a[aria-current=page]")).to_have_count(1)
                                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, platform, section)
                                    expect(page.locator("#account-connect-entry")).to_be_visible()
                                    expect(page.locator('a[href="/account-login/"]').first).to_have_count(1)
                                    if width == 1440:
                                        expect(page.locator('.sidebar-extension-guide')).to_be_visible()
                                    expect(page.locator('a[href*="/browser-extension/download"]')).to_have_count(0)
                                    assert page.locator("#auth-dialog").is_hidden()
                                    if width == 1440:
                                        style = page.evaluate("""() => ({sidebar:getComputedStyle(document.querySelector('.sidebar')).backgroundColor,width:getComputedStyle(document.querySelector('.sidebar')).width,active:getComputedStyle(document.querySelector('.sidebar nav a.active')).backgroundColor,font:getComputedStyle(document.documentElement).fontFamily})""")
                                        if common_style is None:
                                            common_style = style
                                        assert style == common_style, (platform, section, style)
                                        assert page.evaluate("document.querySelector('.sidebar-note').getBoundingClientRect().bottom <= innerHeight")
                                    if section == "tasks":
                                        page.screenshot(path=str(output / f"{slug}-{width}.png"), full_page=True)
                                    if section in ("tasks", "accounts", "nodes"):
                                        page.locator("#main-create, #new-task").click()
                                        dialog = page.locator("dialog[open]")
                                        expect(dialog).to_be_visible()
                                        assert dialog.bounding_box()["width"] <= width
                                        expect(dialog.locator("input:focus,select:focus,textarea:focus")).to_have_count(1)
                                        dialog.get_by_role("button", name="关闭", exact=True).click()
                                expect(page.locator("#token-button")).to_have_text("退出登录")

                        # An in-flight refresh must still render the latest selected page.
                        page.add_init_script("""const originalFetch=window.fetch;window.fetch=async(...args)=>{if(String(args[0]).includes('/api/douyin/overview'))await new Promise(resolve=>setTimeout(resolve,350));return originalFetch(...args);};""")
                        page.goto(origin + "/douyin", wait_until="domcontentloaded")
                        page.locator('.sidebar nav a[href="#accounts"]').click()
                        expect(page.locator("#account-list")).to_contain_text("添加第一个抖音账号")

                        # A failed GET keeps the page and can be recovered without replaying a POST.
                        page.route("**/api/douyin/overview", lambda route: route.abort())
                        page.locator("#refresh").click()
                        expect(page.locator("#workspace-feedback")).to_be_visible()
                        page.unroute("**/api/douyin/overview")
                        page.locator("#workspace-feedback button").click()
                        expect(page.locator("#workspace-feedback")).to_be_hidden()

                        # Typing should not be interrupted by periodic rerenders.
                        page.goto(origin + "/douyin?check=typing#videos")
                        expect(page.locator("#updated-at")).to_contain_text("最近更新")
                        requests = []
                        page.on("request", lambda request: requests.append(request.url))
                        page.locator('#video-search input[name="q"]').fill("尚未提交的搜索")
                        before = len(requests)
                        page.wait_for_timeout(7500)
                        assert len(requests) == before, requests[before:]
                        expect(page.locator('#video-search input[name="q"]')).to_have_value("尚未提交的搜索")

                        # Bilibili keeps video/comment searches separate and reports form errors inline.
                        page.goto(origin + "/bilibili#videos")
                        page.locator('#search input[name="q"]').fill("视频关键词")
                        page.locator("#search button").first.click()
                        expect(page.locator('#search input[name="q"]')).to_have_value("视频关键词")
                        page.locator('.sidebar a[href="#comments"]').click()
                        expect(page.locator('#search input[name="q"]')).to_have_value("")
                        page.locator('.sidebar a[href="#videos"]').click()
                        expect(page.locator('#search input[name="q"]')).to_have_value("视频关键词")
                        page.locator("#new-task").click()
                        page.locator("#task-kind").select_option("url")
                        expect(page.locator("#max-videos")).to_be_disabled()
                        page.locator("#task-target").fill("不是有效的视频链接")
                        page.locator("#task-form button.primary").click()
                        expect(page.locator("#task-error")).not_to_be_empty()
                        expect(page.locator("#task-dialog")).to_be_visible()
                        expect(page.locator("#task-target")).to_have_value("不是有效的视频链接")

                        # Public HTTP origins do not expose crypto.randomUUID. Drafts must still work.
                        page.goto(origin + "/xhs#outbox")
                        expect(page.locator("#updated-at")).to_contain_text("最近更新")
                        page.evaluate("""() => {
                            Object.defineProperty(crypto, 'randomUUID', {value: undefined});
                            state.accounts = [{id:'http-fixture', name:'离线测试账号', state:'ready', enabled:true}];
                            newOutbound();
                        }""")
                        draft_keys = []

                        def capture_draft(route):
                            draft_keys.append(route.request.post_data_json["request_key"])
                            route.fulfill(status=422, json={"detail": "离线检查已拦截草稿"})

                        page.route("**/api/xhs/outbox", capture_draft)
                        page.route("**/api/xhs/dm/outbox", capture_draft)
                        page.locator("#outbound-target").fill("https://www.xiaohongshu.com/explore/" + "a" * 24)
                        page.locator("#outbound-content").fill("离线草稿检查")
                        page.locator("#outbound-form button[type=submit]").click()
                        expect(page.locator("#outbound-error")).to_contain_text("离线检查已拦截草稿")
                        page.locator('[data-close="outbound-dialog"]').first.click()
                        page.evaluate("newDM()")
                        page.locator("#dm-compose-peer").fill("b" * 24)
                        page.locator("#dm-compose-content").fill("离线私信草稿检查")
                        page.locator("#dm-compose-form button[type=submit]").click()
                        expect(page.locator("#dm-compose-error")).to_contain_text("离线检查已拦截草稿")
                        assert len(draft_keys) == len(set(draft_keys)) == 2
                        assert all(re.fullmatch(r"[0-9a-f]{32}", key) for key in draft_keys)

                        assert not errors, errors
                        print("Workbench UI audit passed: 24 pages x desktop/mobile, shared theme/QR entry/Key login, focus, navigation race, retry, input preservation, separate searches, inline validation and HTTP draft keys. Temporary database only.")
                    finally:
                        browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        if previous_token is None:
            os.environ.pop("CHANNELS_ADMIN_TOKEN", None)
        else:
            os.environ["CHANNELS_ADMIN_TOKEN"] = previous_token


if __name__ == "__main__":
    main()
