"""Check cross-platform navigation and shared authentication on one HTTP server."""
import os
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


def main():
    original_token = os.environ.get("CHANNELS_ADMIN_TOKEN")
    os.environ["CHANNELS_ADMIN_TOKEN"] = "workbench-browser-smoke"
    try:
        with tempfile.TemporaryDirectory(prefix="workbench-ui-") as directory:
            app = create_app(data_dir=directory, start_worker=False)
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
                with sync_playwright() as playwright:
                    chrome = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
                    browser = playwright.chromium.launch(headless=True, **({"executable_path": str(chrome)} if chrome.is_file() else {}))
                    try:
                        page = browser.new_page(viewport={"width": 1440, "height": 960})
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.on("response", lambda response: errors.append(f"{response.status} {response.url}") if "/api/" in response.url and response.status >= 400 else None)
                        page.add_init_script("sessionStorage.setItem('channels_admin_token', 'workbench-browser-smoke')")
                        origin = f"http://127.0.0.1:{port}"
                        page.goto(origin)
                        platforms = [("微信视频号", "/"), ("小红书", "/xhs"), ("抖音", "/douyin"), ("快手", "/kuaishou"), ("哔哩哔哩", "/bilibili")]
                        screenshots = Path(".cache/screenshots")
                        screenshots.mkdir(parents=True, exist_ok=True)
                        for width in (1440, 390):
                            page.set_viewport_size({"width": width, "height": 960 if width == 1440 else 844})
                            for name, path in platforms:
                                navigation = page.get_by_role("navigation", name="切换平台", exact=True)
                                expect(navigation.get_by_role("link")).to_have_count(5)
                                navigation.get_by_role("link", name=name, exact=True).click()
                                expect(page).to_have_url(origin + path)
                                expect(navigation.locator('[aria-current="page"]')).to_have_text(name)
                                expect(page.locator("#stats")).not_to_be_empty()
                                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, path)
                                assert page.evaluate("sessionStorage.getItem('channels_admin_token')") == "workbench-browser-smoke"
                            page.screenshot(path=str(screenshots / f"workbench-{width}.png"), full_page=True)
                        assert not errors, errors
                        print("Workbench browser smoke passed: five platforms, shared token, desktop/mobile navigation, no API or JavaScript errors; temporary database only.")
                    finally:
                        browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
    finally:
        if original_token is None:
            os.environ.pop("CHANNELS_ADMIN_TOKEN", None)
        else:
            os.environ["CHANNELS_ADMIN_TOKEN"] = original_token


if __name__ == "__main__":
    main()
