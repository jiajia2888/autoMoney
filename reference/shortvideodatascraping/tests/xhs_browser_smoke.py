"""Isolated UI checks; the fixture never connects to Xiaohongshu."""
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
from app.xhs.data import XhsError, storage_state
from app.xhs.data import normalize_note, normalize_comments
from app.xhs.models import Account, Note, Comment
from sqlalchemy import select


class BrowserFixture:
    current = None
    writes = []

    def __init__(self, state=None, *, headless=True):
        self.context = self
        self.state = state or storage_state("web_session=ui-assisted-private-cookie")
        self.headless, self.complete, self.closed = headless, headless, False
        BrowserFixture.current = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def guard(self):
        pass

    def login_alive(self):
        return not self.closed

    async def open_login(self):
        return "请在打开的浏览器中完成登录"

    async def identity(self):
        if not self.complete:
            raise XhsError("尚未登录", state="needs_login")
        return {"user_id": "ui-fixture-user" if self.headless else "ui-assisted-user", "nickname": "浏览器测试" if self.headless else "人工登录测试"}

    async def storage_state(self):
        return self.state

    async def check(self):
        return {"identity": await self.identity(), "storage": self.state}

    async def publish_comment(self, job, before_submit, *, dry_run=False):
        if dry_run:
            return {"blocked": True, "note_title": "界面验收笔记", "identity_verified": True}
        before_submit()
        BrowserFixture.writes.append(job)
        return {"comment_id": "ui-sent-" + str(len(BrowserFixture.writes))}


def main():
    with tempfile.TemporaryDirectory(prefix="xhs-ui-") as directory:
        app = create_app(data_dir=directory, start_worker=False, xhs_browser_factory=BrowserFixture)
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
            with sync_playwright() as p:
                executable = os.getenv("XHS_BROWSER_EXECUTABLE") or os.getenv("CHROMIUM_EXECUTABLE")
                browser = p.chromium.launch(headless=True, **({"executable_path": executable} if executable else {}))
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{port}/xhs#accounts")
                expect(page.locator("#account-list")).to_contain_text("添加第一个小红书账号")
                page.locator("#main-create").click()
                page.locator("#account-name").fill("小红书 UI 测试")
                page.locator("#cookie-import summary").click()
                page.locator("#account-cookies").fill("web_session=ui-private-cookie")
                page.locator("#account-save-only").click()
                expect(page.locator("#account-dialog")).not_to_be_visible()
                expect(page.locator("#account-list")).to_contain_text("已加密保存")
                assert "ui-private-cookie" not in page.locator("#account-list").inner_text()
                page.locator('[data-action="check"]').click()
                expect(page.locator("#account-list")).to_contain_text("浏览器测试")
                page.locator('[data-action="edit-account"]').click()
                expect(page.locator("#account-cookies")).to_have_value("")
                page.locator('#account-dialog [data-close="account-dialog"]').first.click()
                page.locator('nav [data-page="tasks"]').click()
                page.locator("#main-create").click()
                page.locator("#task-kind").select_option("url")
                expect(page.locator("#max-notes")).to_be_disabled()
                page.locator("#task-target").fill("https://www.xiaohongshu.com/explore/" + "a" * 24 + "?xsec_token=fixture-token")
                page.locator("#task-form [type=submit]").click()
                expect(page.locator("#task-dialog")).not_to_be_visible()
                expect(page.locator("#task-list")).to_contain_text("笔记链接")
                page.locator('[data-action="pause"]').click()
                expect(page.locator("#task-list")).to_contain_text("已暂停")
                page.locator('[data-action="resume"]').click()
                expect(page.locator('[data-action="pause"]')).to_be_visible()
                page.locator('[data-action="task-logs"]').click()
                expect(page.locator("#task-detail")).to_contain_text("已创建小红书采集任务")
                page.locator('#detail-dialog [data-close="detail-dialog"]').click()
                page.locator('#task-tabs [data-status="succeeded"]').click()
                expect(page.locator("#task-list")).to_contain_text("还没有这类采集任务")
                for key in ("notes", "comments", "accounts"):
                    page.locator(f'nav [data-page="{key}"]').click()
                    expect(page.locator(f"#{key}-page")).to_be_visible()
                page.locator("#main-create").click()
                page.locator("#account-name").fill("浏览器辅助测试")
                expect(page.locator("#account-cookies")).not_to_be_visible()
                page.locator("#account-submit").click()
                expect(page.locator("#login-title")).to_have_text("浏览器辅助登录")
                expect(page.locator("#qr-image")).not_to_be_visible()
                assert BrowserFixture.current.headless is False
                page.reload()
                expect(page.locator("#login-banner")).to_be_visible()
                page.locator("#open-login-progress").click()
                page.locator('[data-action="cancel-login"]').click()
                expect(page.locator("#qr-message")).to_contain_text("已取消")
                assert BrowserFixture.current.closed
                page.locator('#qr-dialog [data-close="qr-dialog"]').click()
                assisted = page.locator(".node-card").filter(has_text="浏览器辅助测试")
                expect(assisted).to_contain_text("等待登录")
                assisted.locator('[data-action="browser-login"]').click()
                expect(page.locator("#qr-dialog")).to_be_visible()
                BrowserFixture.current.complete = True
                page.locator('[data-action="confirm-login"]').click()
                expect(page.locator("#qr-message")).to_contain_text("已加密保存", timeout=10000)
                expect(page.locator("#login-controls")).not_to_be_visible()
                page.locator('#qr-dialog [data-close="qr-dialog"]').click()
                expect(assisted).to_contain_text("人工登录测试")
                assert "ui-assisted-private-cookie" not in assisted.inner_text()
                note_id = "a" * 24
                with app.state.factory.begin() as session:
                    session.add(Note(**normalize_note({"noteId": note_id, "title": "界面验收笔记", "type": "normal", "desc": "正文"})))
                    session.flush()
                    session.add(Comment(note_id=note_id, **normalize_comments([{"id": "c-ui-root", "content": "原评论", "userInfo": {"nickname": "评论者"}}], 1, False)[0]))
                page.locator('nav [data-page="notes"]').click()
                page.locator('#note-list [data-outbox="compose"]').click()
                expect(page.locator('#outbound-form [name=note_id]')).to_have_value(note_id)
                text = "界面测试内容\n<script>window.unwanted=true</script>"
                page.locator('#outbound-content').fill(text)
                page.locator('#outbound-form [type=submit]').click()
                expect(page.locator('#outbound-detail-dialog')).to_be_visible()
                expect(page.locator('.outbound-text')).to_have_text(text)
                assert not page.evaluate('!!window.unwanted')
                assert len(BrowserFixture.writes) == 0
                with app.state.factory.begin() as session:
                    for saved in session.scalars(select(Account)).all():
                        saved.next_at = 0
                page.locator('[data-outbox="check"]').click()
                expect(page.locator('#outbound-status')).to_contain_text('检查通过')
                assert len(BrowserFixture.writes) == 0
                with app.state.factory.begin() as session:
                    for saved in session.scalars(select(Account)).all():
                        saved.next_at = 0
                page.locator('[data-outbox="send"]').click()
                expect(page.locator('#outbound-status')).to_contain_text('发送成功')
                assert len(BrowserFixture.writes) == 1
                page.locator('#outbound-detail-dialog [data-close]').first.click()
                page.locator('nav [data-page="comments"]').click()
                expect(page.locator('#comment-list')).to_contain_text('原评论', timeout=12000)
                page.locator('#comment-list [data-outbox="compose"]').click()
                expect(page.locator('#outbound-kind')).to_have_value('reply')
                expect(page.locator('#outbound-comment-id')).to_have_value('c-ui-root')
                page.locator('#outbound-content').fill('回复指定评论的测试内容')
                page.locator('#outbound-form [type=submit]').click()
                expect(page.locator('#outbound-detail')).to_contain_text('原评论')
                with app.state.factory.begin() as session:
                    for saved in session.scalars(select(Account)).all():
                        saved.next_at = 0
                page.locator('[data-outbox="send"]').click()
                expect(page.locator('#outbound-status')).to_contain_text('发送成功')
                assert BrowserFixture.writes[-1]['comment_id'] == 'c-ui-root'
                page.locator('#outbound-detail-dialog [data-close]').first.click()
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "outbox mobile overflow"
                page.locator('#main-create').click()
                expect(page.locator('#outbound-dialog')).to_be_visible()
                assert page.locator('#outbound-dialog').bounding_box()['width'] <= 390
                page.locator('#outbound-dialog [data-close]').first.click()
                page.locator('nav [data-page="accounts"]').click()
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "mobile overflow"
                page.locator("#main-create").click()
                expect(page.locator("#account-dialog")).to_be_visible()
                assert page.locator("#account-dialog").bounding_box()["width"] <= 390
                assert not errors, errors
                output = Path("test-results/xhs")
                output.mkdir(parents=True, exist_ok=True)
                page.locator('#account-dialog [data-close="account-dialog"]').first.click()
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.screenshot(path=str(output / "accounts.png"), full_page=True)
                page.locator('nav [data-page="outbox"]').click()
                expect(page.locator('#outbox-page')).to_be_visible()
                expect(page.locator('#page-title')).to_have_text('评论互动')
                expect(page.locator('#outbox-list')).to_contain_text('已发送')
                page.screenshot(path=str(output / "outbox.png"), full_page=True)
                browser.close()
                print("XHS UI passed: assisted login, cookie import, tasks, notes/comments, publishing preview, dry run, comment/reply submission and mobile layout. Fixture data only.")
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
