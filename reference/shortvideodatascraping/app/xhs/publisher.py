"""Submit through the site's composer and inspect its signed request/response."""
from __future__ import annotations

import asyncio
import json
import re
import time
from contextlib import suppress
from urllib.parse import urlsplit

from .browser import SCROLL, STATE
from .data import XhsError, get, target_url

POST_PATH = "/api/sns/web/v1/comment/post"
POST_HOSTS = {"edith.xiaohongshu.com", "www.xiaohongshu.com"}


def validate_payload(payload, job):
    if not isinstance(payload, dict) or payload.get("note_id") != job["note_id"] or payload.get("content") != job["content"]:
        raise XhsError("网页生成的笔记或评论内容与草稿不一致，已阻止发送")
    parent = payload.get("target_comment_id") or ""
    if parent != job["comment_id"]:
        raise XhsError("网页生成的回复目标与评论 ID 不一致，已阻止发送")


def acknowledged(status, body, job):
    if isinstance(body, dict):
        code = body.get("code")
        if 400 <= status < 500 or (200 <= status < 300 and (body.get("success") is False or isinstance(code, int) and not isinstance(code, bool) and code != 0)):
            hint = body.get("msg") or body.get("message") or ""
            hint = re.sub(r"https?://\S+", "[链接]", str(hint))
            hint = re.sub(r"(?i)(web_session|cookie|authorization|x-s|xsec_token)\s*[:=]\s*\S+", r"\1=[已隐藏]", hint)
            hint = " ".join(hint.split())[:200]
            error = XhsError(f"小红书拒绝发送（HTTP {status}，错误码 {code if isinstance(code, int) else '未知'}）" + ("：" + hint if hint else "，请检查账号及原笔记"))
            error.rejected = True
            raise error
        if 200 <= status < 300 and (body.get("success") is True or type(code) is int and code == 0):
            data = body.get("data") or {}
            comment = data.get("comment") or data
            if isinstance(comment, dict):
                identity = str(comment.get("id") or comment.get("comment_id") or "")
                if re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", identity):
                    if comment.get("note_id", job["note_id"]) != job["note_id"] or comment.get("content", job["content"]) != job["content"]:
                        raise XhsError("发送回执与草稿不一致，请到原笔记核实结果")
                    return {"comment_id": identity}
    raise XhsError("未获得可确认的发送回执，请到原笔记核实结果")


async def find_reply(browser, comment_id):
    # An ID is mandatory: matching by username could reply to a different comment.
    target = browser.page.locator('[id=' + json.dumps("comment-" + comment_id) + ']')
    deadline = time.monotonic() + 65
    for _ in range(35):
        if time.monotonic() > deadline:
            break
        if await target.count() and await target.first.is_visible():
            return target.first
        await browser.expand_replies()
        if await target.count() and await target.first.is_visible():
            return target.first
        await browser.page.evaluate(SCROLL)
        await asyncio.sleep(1)
        await browser.guard(require_login=True)
    raise XhsError("未在当前笔记中找到指定评论，未发送；评论可能已删除、折叠或尚未加载")


async def publish_comment(browser, job, before_submit, *, dry_run=False):
    page = browser.page
    loop = asyncio.get_running_loop()
    outcome = loop.create_future()
    armed = reserved = finished = False
    inspection = {}

    def fail(error):
        if not outcome.done():
            outcome.set_exception(error)

    async def intercept(route):
        nonlocal reserved
        request = route.request
        parsed = urlsplit(request.url)
        write = request.method not in ("GET", "HEAD", "OPTIONS")
        comment_write = write and "/comment/" in parsed.path
        if write and finished:
            return await route.abort()
        if not write or not armed and not comment_write:
            return await route.fallback()
        # Until the final click, comment writes are blocked. After that click,
        # every mutation except ONE validated comment request is also blocked.
        if not armed or reserved or parsed.scheme != "https" or parsed.hostname not in POST_HOSTS or parsed.port or parsed.path != POST_PATH or request.method != "POST":
            return await route.abort()
        reserved = True
        try:
            try:
                payload = request.post_data_json
            except Exception as exc:
                raise XhsError("网页发布请求格式发生变化，已阻止发送") from exc
            validate_payload(payload, job)
            summary = {**inspection, "request_path": parsed.path, "payload_keys": sorted(payload), "blocked": dry_run}
            if dry_run:
                await route.abort()
                if not outcome.done():
                    outcome.set_result(summary)
                return
            # The database commit is the last action before the external write.
            before_submit()
            # Keep the site's request in Chrome's network stack. APIRequestContext
            # forwarding uses a different HTTP transport from the actual page.
            await route.continue_()
            response = await asyncio.wait_for(request.response(), timeout=20)
            if response is None:
                raise XhsError("浏览器未收到发送回执，请到原笔记核实结果")
            body = await response.json()
            result = acknowledged(response.status, body, job)
            if not outcome.done():
                outcome.set_result(result)
        except BaseException as exc:
            with suppress(Exception):
                await route.abort()
            fail(exc if isinstance(exc, XhsError) else XhsError("发送请求未获得明确回执，请查看发送记录并到原笔记核实"))

    await page.route("**/*", intercept)
    try:
        await browser.goto(target_url(job["url"]))
        await browser.guard(require_login=True)
        identity = await browser.identity()
        if identity["user_id"] != job["user_id"]:
            raise XhsError("浏览器登录身份与所选账号不同，已阻止发送", state="needs_login")
        detail = None
        for _ in range(15):
            snapshot = await page.evaluate(STATE) or {}
            detail = (snapshot.get("details") or {}).get(job["note_id"])
            if isinstance(detail, dict) and detail.get("note"):
                break
            await asyncio.sleep(1)
        if not detail or not detail.get("note"):
            raise XhsError("笔记不可访问，未发送；请更新带 xsec_token 的完整分享链接或重新采集该笔记")
        current_id = urlsplit(page.url).path.rstrip("/").rsplit("/", 1)[-1].lower()
        if current_id != job["note_id"] or get(detail["note"], "noteId", "note_id") != job["note_id"]:
            raise XhsError("实际打开的笔记与草稿目标不一致，已阻止发送")
        inspection.update(note_title=str(detail["note"].get("title") or ""), note_id=job["note_id"], kind=job["kind"], comment_id=job["comment_id"], identity_verified=True)
        if job["kind"] == "reply":
            target = await find_reply(browser, job["comment_id"])
            await target.scroll_into_view_if_needed()
            await target.locator(".right .interactions .reply").first.click(timeout=5000)
        box = page.locator(".note-detail-mask .input-box:visible").last
        if not await box.count():
            box = page.locator("div.input-box:visible").last
        # Clicking expands the collapsed composer; fill() alone only focuses it.
        await box.locator(".content-edit").click(timeout=5000)
        editor = box.locator("p.content-input")
        await editor.wait_for(state="visible", timeout=5000)
        await editor.fill(job["content"])
        if (await editor.inner_text()).strip() != job["content"]:
            raise XhsError("输入框内容与草稿不一致，未发送")
        await browser.guard(require_login=True)
        armed = True
        button = page.locator("div.bottom button.submit:visible")
        # A normal click is important: no forced clicks on hidden/disabled controls.
        await button.click(timeout=8000)
        try:
            return await asyncio.wait_for(asyncio.shield(outcome), timeout=25)
        except asyncio.TimeoutError as exc:
            raise XhsError("网页未生成受支持的发送请求，或回执超时；请查看发送记录") from exc
    finally:
        # Keep the interception until this browser closes. A delayed site retry
        # after an aborted dry-run request must never escape onto the network.
        finished = True
        armed = False
        if outcome.done() and not outcome.cancelled():
            # Consume exceptions if a click failed while its route was completing.
            outcome.exception()
        elif not outcome.done():
            outcome.cancel()
