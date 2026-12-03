"""Browser UI + real isolated server, simulated phone confirmation; no platform traffic."""
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.main import create_app
from scan_fixtures import FACTORIES, KWARGS, reset


def main():
    reset()
    os.environ["CHANNELS_ADMIN_TOKEN"] = "offline-scan-admin"
    os.environ["CHANNELS_ALLOW_ANONYMOUS"] = "0"
    os.environ["CHANNELS_ENABLE_SERVER_LOGIN"] = "0"
    output = Path("test-results/scan-login")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="scan-ui-") as directory:
        app = create_app(data_dir=directory, start_worker=False, **KWARGS)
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
            with sync_playwright() as playwright, httpx.Client(base_url=origin) as api:
                browser = playwright.chromium.launch(headless=True, executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe")
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 1000})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(origin + "/login?next=/admin")
                    page.locator("#login-key").fill("offline-scan-admin")
                    page.locator("#login-form button").click()
                    expect(page.locator("#create-tenant")).to_be_visible()
                    page.locator('#create-tenant [name="name"]').fill("协作工作空间")
                    page.locator('#create-tenant [name="member_name"]').fill("成员一")
                    page.locator("#create-tenant button").click()
                    expect(page.locator("#issued-key")).to_be_visible()
                    first_key = page.locator("#issued-value").input_value()
                    page.locator("#dismiss-key").click()
                    page.locator('#create-member [name="name"]').fill("成员二")
                    page.locator("#create-member button").click()
                    expect(page.locator("#issued-key")).to_be_visible()
                    second_key = page.locator("#issued-value").input_value()
                    assert first_key != second_key
                    expect(page.locator("#member-list")).to_contain_text("成员一")
                    expect(page.locator("#member-list")).to_contain_text("成员二")
                    page.locator("#dismiss-key").click()
                    assert page.locator("#issued-value").input_value() == ""
                    page.screenshot(path=str(output / "admin.png"), full_page=True)
                    admin = {"Authorization": "Bearer offline-scan-admin", "X-Requested-With": "channels-console"}
                    other = api.post("/api/admin/tenants", json={"name": "隔离工作空间"}, headers=admin).json()
                    page.context.clear_cookies()
                    page.goto(origin + "/login")
                    page.locator("#login-key").fill(first_key)
                    page.locator("#login-form button").click()
                    expect(page.locator("#tenant-label")).to_contain_text("协作工作空间")
                    assert not page.evaluate("JSON.stringify(sessionStorage)").find(first_key) >= 0
                    account_ids = {}
                    for width in (1440, 390):
                        page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
                        for platform, factory in FACTORIES.items():
                            factory.completed = False
                            page.goto(origin + "/" + platform + "#accounts")
                            expect(page.locator("#client-login-panel")).to_be_visible()
                            if width == 1440:
                                page.locator("#main-create, #new-task").click()
                                page.locator('#account-form [name="name"]').fill("手机扫码账号")
                                page.locator("#account-form button.primary").click()
                            else:
                                page.locator('.node-actions button').filter(has_text="扫码登录").click()
                            expect(page.locator("#scan-code")).to_be_visible(timeout=8000)
                            expect(page.locator("#scan-overlay")).to_be_hidden()
                            assert page.locator("#scan-code").evaluate("img=>img.complete && img.naturalWidth>0")
                            assert page.locator("#client-login-dialog").bounding_box()["width"] <= width, (platform, width, page.locator("#client-login-dialog").bounding_box())
                            if width == 1440:
                                saved = json.loads(page.evaluate("sessionStorage.jiliu_scan_login"))
                                account_ids[platform] = saved["account_id"]
                                denied = api.get(f"/api/{platform}/logins/{saved['id']}", headers={"Authorization": "Bearer " + other["member"]["key"]})
                                assert denied.status_code == 404
                                page.locator("#scan-cancel").click()
                                expect(page.locator("#scan-overlay-title")).to_have_text("扫码已取消")
                                page.locator("#scan-refresh").click()
                                expect(page.locator("#scan-code")).to_be_visible()
                                fresh = json.loads(page.evaluate("sessionStorage.jiliu_scan_login"))
                                assert fresh["id"] != saved["id"]
                                page.reload()
                                expect(page.locator("#scan-progress")).to_be_visible()
                                page.locator("#scan-progress").click()
                                expect(page.locator("#scan-code")).to_be_visible()
                            page.screenshot(path=str(output / f"{platform}-{width}.png"), full_page=True)
                            factory.completed = True
                            expect(page.locator("#scan-overlay-title")).to_have_text("登录成功", timeout=10000)
                            page.locator("#scan-done").click()
                            expect(page.locator(".node-details")).to_contain_text("已加密保存")
                            shared = api.get(f"/api/{platform}/accounts", headers={"Authorization": "Bearer " + second_key}).json()
                            assert shared[0]["id"] == account_ids[platform] and shared[0]["state"] == "ready"
                            assert page.locator('a[href*="/browser-extension"]').count() == 0
                            assert page.locator('[data-desktop-login]').count() == (0 if platform == 'bilibili' else 1)
                    page.goto(origin + "/xhs#accounts")
                    page.route("**/api/xhs/accounts/*/login", lambda route: route.fulfill(status=409, json={"detail": "离线测试：平台要求验证"}))
                    page.locator('.node-actions button').filter(has_text="扫码登录").click()
                    expect(page.locator("#scan-overlay-title")).to_have_text("暂时无法获取二维码")
                    expect(page.locator("#scan-message")).to_contain_text("平台要求验证")
                    expect(page.locator("#scan-cancel")).to_be_hidden()
                    expect(page.locator("#scan-refresh")).to_be_visible()
                    page.locator('#scan-close').click()
                    from urllib.parse import parse_qs, urlsplit
                    for platform in ('xhs','douyin','kuaishou'):
                        for width in (1440,390):
                            page.set_viewport_size({'width':width,'height':1000 if width==1440 else 844})
                            page.goto(origin+'/'+platform+'#accounts')
                            page.locator('[data-desktop-login]').click()
                            expect(page.locator('#desktop-title')).to_have_text('准备本机助手')
                            expect(page.locator('#desktop-launch')).to_have_count(0)
                            page.locator('#desktop-next').click()
                            expect(page.locator('#desktop-title')).to_have_text('打开本机助手')
                            uri=page.locator('#desktop-launch').get_attribute('href')
                            query=parse_qs(urlsplit(uri).query)
                            assert query['server']==[origin]
                            assert first_key not in uri and second_key not in uri
                            claim=api.post('/client-helper/connect',json={'ticket':query['ticket'][0]})
                            assert claim.status_code==200,claim.text
                            expect(page.locator('#desktop-title')).to_have_text('在本机完成登录',timeout=6000)
                            assert page.locator('#desktop-login-dialog').bounding_box()['width']<=width
                            page.screenshot(path=str(output/f'{platform}-desktop-helper-{width}.png'),full_page=True)
                            upload=api.post('/client-helper/upload',headers={'Authorization':'Bearer '+claim.json()['upload_token']},json={'cookies':FACTORIES[platform].cookie})
                            assert upload.status_code==200,upload.text
                            expect(page.locator('#desktop-title')).to_have_text('账号已连接',timeout=8000)
                            expect(page.locator('#desktop-message')).to_contain_text('加密保存')
                            page.locator('#desktop-close').click()
                    binary=api.get('/client-helper/download',headers={'Range':'bytes=0-1'})
                    assert binary.status_code==206 and binary.content==b'MZ'
                    assert not errors, errors
                    print("Scan and desktop UI passed: four-platform QR; three-platform guided EXE login x desktop/mobile; capability claim/upload/verified save; binary download; tenant isolation. Offline fixtures only.")
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
