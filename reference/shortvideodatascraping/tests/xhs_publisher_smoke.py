"""Exercise the real Playwright composer adapter entirely against local fixtures."""
import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.async_api import Route, async_playwright
from app.xhs.browser import Browser
from app.xhs.data import XhsError

NOTE = "a" * 24


def document(parent="", wrong_target=False):
    state = {"user": {"userInfo": {"userId": "fixture-user", "nickname": "测试"}}, "note": {"noteDetailMap": {NOTE: {"note": {"noteId": NOTE, "title": "离线测试笔记"}}}}}
    return '''<!doctype html><meta charset="utf-8"><div class="note-detail-mask">
      <div id="comment-c1"><div class="right"><div class="interactions"><button class="reply">回复</button></div></div></div>
      <div class="input-box"><div class="content-edit"><p contenteditable="true" class="content-input"></p></div></div>
      <div class="bottom"><button class="submit" style="display:none">发送</button></div></div>
      <script>
      window.__INITIAL_STATE__ = __FIXTURE_STATE__;
      let parent=PARENT;
      document.querySelector('.reply').onclick=()=>{parent='c1'};
      document.querySelector('.content-edit').onclick=()=>{document.querySelector('.submit').style.display='block'};
      document.querySelector('.submit').onclick=()=>{
        const payload={note_id:NOTE, content:document.querySelector('p').innerText, at_users:[]};
        if(parent)payload.target_comment_id=WRONG?'wrong-comment':parent;
        const send=()=>fetch('https://edith.xiaohongshu.com/api/sns/web/v1/comment/post',{method:'POST',body:JSON.stringify(payload)});
        send().catch(()=>setTimeout(()=>send().catch(()=>{}),120));
      };
      </script>'''.replace("__FIXTURE_STATE__", json.dumps(state)).replace("PARENT", json.dumps(parent)).replace("NOTE", json.dumps(NOTE)).replace("WRONG", json.dumps(wrong_target))


async def main():
    async with async_playwright() as p:
        executable = os.getenv("XHS_BROWSER_EXECUTABLE") or os.getenv("CHROMIUM_EXECUTABLE")
        chromium = await p.chromium.launch(headless=True, **({"executable_path": executable} if executable else {}))
        for kind, wrong, mismatch in [("comment", False, False), ("reply", False, False), ("reply", True, False), ("comment", False, True)]:
            context = await chromium.new_context(service_workers="block")
            escaped = []
            async def fixture(route):
                if route.request.method not in ("GET", "HEAD", "OPTIONS"):
                    escaped.append(route.request.method)
                    return await route.abort()
                await route.fulfill(status=200, content_type="text/html", body=document(wrong_target=wrong))
            await context.route("**/*", fixture)
            browser = Browser()
            browser.context, browser.page = context, await context.new_page()
            submitted = []
            job = {"note_id": NOTE, "comment_id": "c1" if kind == "reply" else "", "content": "本地测试\n保留换行", "kind": kind,
                   "user_id": "wrong-user" if mismatch else "fixture-user", "url": "https://www.xiaohongshu.com/explore/" + NOTE}
            if wrong or mismatch:
                try:
                    await browser.publish_comment(job, lambda: submitted.append(True), dry_run=True)
                    raise AssertionError("Mismatched target was accepted")
                except XhsError as exc:
                    assert "不一致" in str(exc) or "不同" in str(exc), str(exc)
            else:
                result = await browser.publish_comment(job, lambda: submitted.append(True), dry_run=True)
                assert result["blocked"] and result["comment_id"] == job["comment_id"]
                # Even a delayed retry or a new write after completion stays blocked.
                await browser.page.evaluate("fetch('https://edith.xiaohongshu.com/unknown/write', {method:'POST',body:'{}'}).catch(()=>{})")
                await asyncio.sleep(.3)
            assert not submitted and not escaped, (submitted, escaped)
            await context.close()
        # Exercise the native request/response path without any external write.
        # Only this test replaces Chrome's continuation with a local response.
        for accepted in (True, False):
            context = await chromium.new_context(service_workers="block")
            async def fixture_document(route):
                await route.fulfill(status=200, content_type="text/html", body=document())
            await context.route("**/*", fixture_document)
            browser = Browser()
            browser.context, browser.page = context, await context.new_page()
            submitted, handled = [], []
            async def local_native_response(route, **kwargs):
                assert submitted == [True], "Request left before persistence boundary"
                assert route.request.method == 'POST'
                handled.append(True)
                body = {"success": True, "code": 0, "data": {"comment": {"id": "local-native-comment"}}} if accepted else {"success": False, "code": -1, "msg": "本地模拟平台拒绝"}
                await route.fulfill(status=200, content_type='application/json', body=json.dumps(body))
            job = {"note_id": NOTE, "comment_id": "", "content": "本地测试", "kind": "comment", "user_id": "fixture-user", "url": "https://www.xiaohongshu.com/explore/" + NOTE}
            with patch.object(Route, 'continue_', local_native_response):
                if accepted:
                    result = await browser.publish_comment(job, lambda: submitted.append(True))
                    assert result['comment_id'] == 'local-native-comment'
                else:
                    try:
                        await browser.publish_comment(job, lambda: submitted.append(True))
                        raise AssertionError('Rejected response was accepted')
                    except XhsError as exc:
                        assert exc.rejected and '本地模拟平台拒绝' in str(exc)
            assert handled == [True]
            await context.close()
        await chromium.close()
    print("XHS publisher browser checks passed: comment/reply request capture, exact target and identity validation, composer expansion, delayed retry blocking. No external traffic.")


if __name__ == "__main__":
    asyncio.run(main())
