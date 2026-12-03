"""Load the real MV3 extension; simulate platform login in an isolated browser/database."""
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import select

from app.browser_extension import package
from app.main import create_app


PLATFORMS = {"xhs": ("xiaohongshu.com", "web_session"), "douyin": ("douyin.com", "sessionid"),
             "kuaishou": ("kuaishou.com", "passToken"), "bilibili": ("bilibili.com", "SESSDATA")}


def main():
    token = "isolated-extension-smoke-token"
    old = os.environ.get("CHANNELS_ADMIN_TOKEN")
    os.environ["CHANNELS_ADMIN_TOKEN"] = token
    browser_calls = []

    def forbidden_browser(*args, **kwargs):
        browser_calls.append(True)
        raise AssertionError("Client login must not open the server browser")

    try:
        with tempfile.TemporaryDirectory(prefix="jiliu-client-login-", ignore_cleanup_errors=True) as directory:
            app = create_app(data_dir=Path(directory) / "database", start_worker=False,
                             xhs_browser_factory=forbidden_browser, douyin_browser_factory=forbidden_browser,
                             kuaishou_browser_factory=forbidden_browser, bilibili_client_factory=forbidden_browser)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            origin = f"http://127.0.0.1:{port}"
            extension = Path(directory) / "extension"
            zipfile.ZipFile(io.BytesIO(package(origin))).extractall(extension)
            extension = extension / "jiliu-cookie-helper"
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
                    # Branded Chrome blocks --load-extension; use an isolated Chromium profile.
                    executable = os.getenv("EXTENSION_TEST_CHROMIUM")
                    if not executable:
                        cached = Path(os.getenv("LOCALAPPDATA", "")) / "ms-playwright/chromium-1200/chrome-win64/chrome.exe"
                        executable = str(cached) if cached.is_file() else None
                    context = p.chromium.launch_persistent_context(str(Path(directory) / "profile"),
                        headless=True, **({"executable_path": executable} if executable else {"channel": "chromium"}),
                        args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}",
                              "--host-resolver-rules=" + ", ".join(f"MAP *.{domain} ~NOTFOUND" for domain, _ in PLATFORMS.values())])
                    try:
                        worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker")
                        errors = []
                        page = context.new_page()
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.set_viewport_size({"width": 1440, "height": 1050})

                        def fixture(route):
                            parsed = urlsplit(route.request.url)
                            if parsed.netloc == urlsplit(origin).netloc:
                                return route.continue_()
                            if parsed.hostname == "127.0.0.1":
                                return route.fulfill(content_type="text/html", body="<!doctype html><title>Unbound origin</title>")
                            domain = next((domain for domain, _ in PLATFORMS.values() if parsed.hostname == domain or parsed.hostname.endswith("." + domain)), None)
                            if not domain:
                                return route.abort()
                            key = next(key for current, key in PLATFORMS.values() if current == domain)
                            if parsed.path == "/fixture-complete":
                                return route.fulfill(body="ok", headers={"Set-Cookie":f"{key}=isolated-cookie-{key}; Domain=.{domain}; Path=/; Secure; HttpOnly; SameSite=None"})
                            return route.fulfill(content_type="text/html", body='<!doctype html><meta charset="utf-8"><title>Offline platform login</title><button id="complete">Complete login</button><script>document.querySelector("button").onclick=()=>fetch("/fixture-complete").then(()=>document.title="Login complete");</script>')

                        context.route("**/*", fixture)
                        page.goto(origin + "/xhs#accounts")
                        expect(page.locator("#auth-dialog")).to_be_visible()
                        page.locator("#admin-token").fill(token)
                        page.locator("#auth-form button[type=submit]").click()
                        expect(page.locator("#helper-detection")).to_contain_text("已连接")

                        for platform, (domain, key) in PLATFORMS.items():
                            context.clear_cookies()
                            page.goto(origin + "/" + platform + "#accounts")
                            expect(page.locator("#helper-detection")).to_contain_text("已连接")
                            page.locator("#main-create, #new-task").click()
                            page.locator('#account-form [name="name"]').fill("offline-" + platform)
                            with context.expect_page() as opened:
                                page.locator('#account-form button[value="login"]').click()
                            login = opened.value
                            # Extension-created tabs can navigate before the automation target attaches.
                            # Reload once after attachment so the offline route handles the document.
                            login.reload()
                            assert urlsplit(login.url).hostname.endswith(domain)
                            expect(page.locator("#client-login-message")).to_contain_text("这台电脑打开")
                            # A failed save must retain the login attempt and allow retry.
                            locked = None
                            if platform == "douyin":
                                from app.douyin.models import Account
                                with app.state.factory.begin() as session:
                                    locked = session.scalar(select(Account).where(Account.name == "offline-douyin"))
                                    locked.lease_until = time.time() + 90
                                    locked = locked.id
                            login.locator("#complete").click()
                            expect(login).to_have_title("Login complete")
                            assert key not in login.evaluate("document.cookie")  # HttpOnly is read by the extension.
                            if locked:
                                expect(page.locator("#client-login-message")).to_contain_text("账号正在使用", timeout=15000)
                                with app.state.factory.begin() as session:
                                    session.get(Account, locked).lease_until = 0
                                page.locator("#helper-retry").click()
                            expect(page.locator("#client-login-message")).to_contain_text("Cookie 已加密保存", timeout=20000)
                            assert worker.evaluate("async () => Object.keys(await chrome.storage.session.get(null)).length") == 0
                            assert not page.evaluate("JSON.stringify(sessionStorage).includes('isolated-cookie-')")
                            response = page.request.get(origin + f"/api/{platform}/accounts", headers={"Authorization":"Bearer " + token})
                            assert response.ok and response.json()[0]["has_session"]
                            assert "isolated-cookie-" not in response.text()
                            login.close()
                            print("Client login passed:", platform, flush=True)

                        # A page matching the hostname but using another port is not bound.
                        outsider = context.new_page()
                        outsider.goto(f"http://127.0.0.1:{port+1}/")
                        denied = outsider.evaluate("""() => new Promise(resolve => {
                            const id='a'.repeat(32);
                            addEventListener('message', event => {if(event.data.source==='jiliu-cookie-helper' && event.data.id===id) resolve(event.data)});
                            postMessage({source:'jiliu-workbench',protocol:1,type:'START',id,platform:'xhs',accountId:'outside'},location.origin);
                        })""")
                        assert denied["ok"] is False
                        assert worker.evaluate("async () => Object.keys(await chrome.storage.session.get(null)).length") == 0
                        outsider.close()

                        # Cancellation removes the pending capture, without saving another cookie.
                        context.clear_cookies()
                        page.goto(origin + "/xhs#accounts")
                        expect(page.locator("#updated-at")).to_contain_text("最近更新")
                        with context.expect_page() as opened:
                            page.locator('[data-action="browser-login"]').click()
                        login = opened.value
                        expect(page.locator("#helper-cancel")).to_be_visible()
                        attempt_id = page.evaluate("JSON.parse(sessionStorage.jiliu_client_login).id")
                        other_tab = context.new_page()
                        other_tab.goto(origin + "/browser-extension/")
                        wrong_tab = other_tab.evaluate("""id => new Promise(resolve => {
                            addEventListener('message', event => {if(event.data.source==='jiliu-cookie-helper' && event.data.id===id) resolve(event.data)});
                            postMessage({source:'jiliu-workbench',protocol:1,type:'POLL',id},location.origin);
                        })""", attempt_id)
                        assert wrong_tab["ok"] is False and "cookies" not in wrong_tab
                        other_tab.close()
                        page.locator("#helper-cancel").click()
                        expect(page.locator("#client-login-dialog")).not_to_be_visible()
                        assert worker.evaluate("async () => Object.keys(await chrome.storage.session.get(null)).length") == 0
                        login.close()

                        output = Path("test-results/client-login")
                        output.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(output / "accounts.png"), full_page=True)
                        page.goto(origin + "/browser-extension/")
                        page.screenshot(path=str(output / "guide-desktop.png"), full_page=True)
                        page.set_viewport_size({"width": 390, "height": 844})
                        page.screenshot(path=str(output / "guide-mobile.png"), full_page=True)
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        assert not errors, errors
                        assert not browser_calls
                        print("Real MV3 extension passed: all four local login tabs, HttpOnly cookies, authenticated encrypted import, failed-save retry, exact-origin rejection, cancellation, no server browsers, no persisted cookies, desktop/mobile guide. Offline fixtures only.")
                    finally:
                        context.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        if old is None:
            os.environ.pop("CHANNELS_ADMIN_TOKEN", None)
        else:
            os.environ["CHANNELS_ADMIN_TOKEN"] = old


if __name__ == "__main__":
    main()
