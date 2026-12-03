from __future__ import annotations

import asyncio
import hashlib
import os
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx

from .data import HOSTS, SITE, XhsError, get, normalize_comments, target_url, video_url


# Read the site's rendered state. All requests/signatures are produced by the site.
STATE = """() => {
  const s = window.__INITIAL_STATE__;
  if (!s) return null;
  const unref = v => v && v.value !== undefined ? v.value : v && v._value !== undefined ? v._value : v;
  const user = unref(s.user?.userInfo);
  const notes = unref(s.user?.notes);
  const tab = unref(s.user?.activeTab)?.index || 0;
  return JSON.parse(JSON.stringify({user, search: unref(s.search?.feeds),
    creator: Array.isArray(notes?.[tab]) ? notes[tab] : notes,
    searchHasMore: unref(s.search?.hasMore), creatorHasMore: unref(s.user?.hasMore),
    details: unref(s.note?.noteDetailMap)}));
}"""
SCROLL = """() => {
  const el = ['.note-scroller','.comments-container'].map(s=>document.querySelector(s))
    .find(e=>e && e.scrollHeight > e.clientHeight);
  if (el) el.scrollBy(0, 750); else window.scrollBy(0, 900);
}"""
LISTING_WAIT_SECONDS = 30


class Browser:
    def __init__(self, state=None, *, headless=True):
        self.state = state
        self.headless = headless
        self.playwright = self.browser = self.context = self.page = None

    async def __aenter__(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise XhsError("请先安装 requirements-xhs.txt 和 Playwright Chromium", state="unavailable") from exc
        try:
            self.playwright = await async_playwright().start()
            executable = os.getenv("XHS_BROWSER_EXECUTABLE")
            self.browser = await self.playwright.chromium.launch(headless=self.headless, **({"executable_path": executable} if executable else {}))
            self.context = await self.browser.new_context(storage_state=self.state, viewport={"width": 1440, "height": 1000}, locale="zh-CN", service_workers="block")
            self.page = await self.context.new_page()
            async def navigation_guard(route):
                request = route.request
                if request.is_navigation_request() and request.frame == self.page.main_frame and urlsplit(request.url).hostname not in HOSTS:
                    await route.abort()
                else:
                    await route.continue_()
            await self.page.route("**/*", navigation_guard)
            self.page.set_default_timeout(12000)
            self.page.set_default_navigation_timeout(30000)
            return self
        except Exception as exc:
            await self.__aexit__(None, None, None)
            raise XhsError("小红书浏览器启动失败，请安装 Chromium 或设置 XHS_BROWSER_EXECUTABLE", state="unavailable") from exc

    async def __aexit__(self, *args):
        if self.browser:
            with suppress(Exception):
                await self.browser.close()
            self.browser = None
        if self.playwright:
            with suppress(Exception):
                await self.playwright.stop()
            self.playwright = None

    async def goto(self, url):
        await self.page.goto(url, wait_until="domcontentloaded")
        # Hydration may follow the initial document by several seconds.
        for _ in range(20):
            if await self.page.evaluate("() => !!window.__INITIAL_STATE__"):
                break
            await asyncio.sleep(.5)
        await self.guard()

    async def guard(self, require_login=False):
        url = urlsplit(self.page.url)
        if url.hostname not in ("www.xiaohongshu.com", "xiaohongshu.com"):
            raise XhsError("小红书跳转到了非预期页面，请检查分享链接")
        body = (await self.page.locator("body").inner_text())[:12000]
        if "300012" in body and "当前网络存在风险" in body:
            raise XhsError("小红书返回 300012：当前网络存在风险，请切换可靠网络后重新登录", state="verification")
        challenge = self.page.locator('.captcha-container, .verify-container, #captcha')
        if (await challenge.count() and await challenge.first.is_visible()) or (len(body) < 1200 and any(text in body for text in ("访问频次异常", "网络环境存在风险", "请完成验证", "滑块验证"))):
            raise XhsError("小红书要求人工验证，请在浏览器处理后更新会话", state="verification")
        if require_login and await self.page.locator(".login-container").is_visible():
            raise XhsError("小红书登录已失效，请重新扫码或导入 Cookie", state="needs_login")

    async def identity(self):
        state = await self.page.evaluate(STATE) or {}
        user = state.get("user") or {}
        identity = get(user, "userId", "user_id")
        # A web_session cookie can exist for a guest; validate page identity too.
        if not identity or user.get("guest"):
            raise XhsError("尚未确认小红书登录身份，请完成扫码或更新 Cookie", state="needs_login")
        return {"user_id": str(identity), "nickname": str(user.get("nickname") or user.get("nickName") or "")}

    async def check(self):
        await self.goto(SITE + "/explore")
        await asyncio.sleep(1)
        await self.guard(require_login=True)
        return {"identity": await self.identity(), "storage": await self.context.storage_state()}

    async def publish_comment(self, job, before_submit, *, dry_run=False):
        from .publisher import publish_comment
        return await publish_comment(self, job, before_submit, dry_run=dry_run)

    def login_alive(self):
        if not self.browser or not self.browser.is_connected():
            return False
        pages = [p for p in self.context.pages if not p.is_closed() and urlsplit(p.url).hostname in HOSTS]
        if not pages:
            return False
        self.page = pages[-1]
        return True

    async def open_login(self):
        """Keep verification pages visible so the human can finish the login."""
        try:
            await self.goto(SITE + "/explore")
            await self.page.bring_to_front()
            await self.show_login()
        except XhsError as exc:
            if exc.state != "verification":
                raise
            await self.page.bring_to_front()
            return str(exc)
        return "请在打开的浏览器中登录小红书；完成后会自动保存会话并关闭登录窗口"

    async def show_login(self):
        await self.guard()
        if await self.page.locator(".login-container").is_visible():
            return
        if not await self.page.locator(".login-container .qrcode-img").count():
            button = self.page.get_by_text("登录", exact=True)
            if await button.count() and await button.first.is_visible():
                await button.first.click(timeout=2500)
            else:
                search = self.page.locator('input[placeholder*="登录"]')
                if await search.count() and await search.first.is_visible():
                    await search.first.click(timeout=2500)

    async def qr(self):
        await self.goto(SITE + "/explore")
        locator = self.page.locator(".login-container .qrcode-img")
        for step in range(40):
            await self.guard()
            if await locator.count() and await locator.first.is_visible():
                if await locator.first.evaluate("img => img.complete && img.naturalWidth > 0"):
                    return await locator.first.screenshot(type="png")
            if step in (0, 6, 15):
                # A delayed automatic modal may cover the search input mid-click.
                # Let it finish mounting instead of failing the entire QR request.
                with suppress(Exception):
                    await self.show_login()
            await asyncio.sleep(.5)
        raise XhsError("平台登录页未提供二维码，请检查服务器网络后刷新重试")

    async def discover(self, task):
        url = SITE + "/search_result?" + urlencode({"keyword": task.target, "source": "web_explore_feed"}) if task.kind == "keyword" else task.target
        await self.goto(url)
        await self.guard(require_login=True)
        found, stagnant, pages = {}, 0, 0
        first_page_deadline = time.monotonic() + LISTING_WAIT_SECONDS
        while pages < 35:
            state = await self.page.evaluate(STATE) or {}
            items = state.get("search" if task.kind == "keyword" else "creator")
            if not isinstance(items, list):
                if time.monotonic() >= first_page_deadline:
                    raise XhsError("页面结果未能加载，请稍后重试或检查当前会话的访问状态", retryable=True)
                await self.guard(require_login=True)
                await asyncio.sleep(1)
                continue
            before = len(found)
            for item in items:
                if not isinstance(item, dict):
                    continue
                identity = str(item.get("id") or "")
                card = get(item, "noteCard", "note_card", {})
                token = get(item, "xsecToken", "xsec_token")
                if len(identity) == 24 and card and token:
                    found[identity] = {"id": identity, "url": SITE + "/explore/" + identity + "?" + urlencode({"xsec_token": token, "xsec_source": "pc_search" if task.kind == "keyword" else "pc_user"})}
                    if len(found) >= task.max_notes:
                        return {"queue": list(found.values()), "complete": True, "reason": "已达到笔记数量上限"}
            if not found:
                # Hydrated state exists before the asynchronous search finishes.
                # Empty reads during that time must not exhaust the scroll budget.
                if time.monotonic() >= first_page_deadline:
                    if items:
                        raise XhsError("列表已加载，但缺少有效笔记或访问参数，需要检查页面适配")
                    raise XhsError("等待搜索或主页结果超时，当前会话尚未返回可见笔记", retryable=True)
                await self.guard(require_login=True)
                await asyncio.sleep(1)
                continue
            pages += 1
            stagnant = stagnant + 1 if before == len(found) else 0
            has_more = state.get("searchHasMore" if task.kind == "keyword" else "creatorHasMore")
            if has_more is False:
                return {"queue": list(found.values()), "complete": True, "reason": "页面已返回列表结束"}
            if stagnant >= 4:
                break
            await self.page.evaluate("() => window.scrollBy(0, 950)")
            await asyncio.sleep(1.5)
            await self.guard(require_login=True)
        return {"queue": list(found.values()), "complete": False, "reason": "列表停止增长，未确认已到末页"}

    async def expand_replies(self):
        from playwright.async_api import Error as BrowserError
        # Expanding one thread can remove/reorder other buttons. Snapshot element
        # handles instead of indexing the changing locator after every click.
        buttons = await self.page.locator(".show-more").element_handles()
        try:
            for button in buttons[:8]:
                try:
                    if not await button.is_visible():
                        continue
                    text = await button.inner_text()
                    if "回复" in text and "收起" not in text:
                        await button.click(timeout=1500)
                        await asyncio.sleep(.3)
                except BrowserError:
                    if self.page.is_closed():
                        raise XhsError("评论页面已关闭，将从当前笔记重试", retryable=True)
                    # A detached/replaced button is normal during rendering.
                    # The next loop takes a fresh snapshot and checks completeness.
                    continue
        finally:
            for button in buttons:
                with suppress(BrowserError):
                    await button.dispose()

    async def detail(self, url, task, destination):
        started = time.monotonic()
        await self.goto(target_url(url))
        await self.guard(require_login=True)
        detail = None
        for _ in range(15):
            state = await self.page.evaluate(STATE) or {}
            details = state.get("details") or {}
            note_id = self.page.url.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]
            detail = details.get(note_id)
            if isinstance(detail, dict) and detail.get("note"):
                break
            await asyncio.sleep(1)
        if not detail or not detail.get("note"):
            raise XhsError("笔记详情未加载；可能需要带 xsec_token 的完整分享链接，或笔记已不可见")
        comments = []
        complete, reason, stagnant, previous = not task.max_comments, "本任务仅采集笔记" if not task.max_comments else "", 0, -1
        deadline = started + 110
        for _ in range(55 if task.max_comments else 1):
            if time.monotonic() > deadline:
                break
            state = await self.page.evaluate(STATE) or {}
            detail = (state.get("details") or {}).get(note_id) or detail
            block = detail.get("comments") or {}
            raw_comments = block.get("list") or []
            comments = normalize_comments(raw_comments, task.max_comments, task.replies)
            if not task.max_comments:
                break
            if len(comments) >= task.max_comments:
                complete, reason = True, "已达到评论数量上限（含回复）"
                break
            pending_replies = task.replies and any((metric_value := get(c, "subCommentCount", "sub_comment_count", 0)) and (not str(metric_value).isdigit() or int(metric_value) > len(get(c, "subComments", "sub_comments", []))) for c in raw_comments)
            has_more = get(block, "hasMore", "has_more", None)
            if has_more is False and not pending_replies:
                complete, reason = True, "评论列表已返回结束"
                break
            stagnant = stagnant + 1 if previous == len(comments) else 0
            previous = len(comments)
            if stagnant >= 5:
                reason = "评论停止增长，部分回复或后续分页未能加载"
                break
            if task.replies:
                await self.expand_replies()
            await self.page.evaluate(SCROLL)
            await asyncio.sleep(1)
            await self.guard(require_login=True)
        media = {}
        if task.download and detail["note"].get("type") == "video":
            try:
                media = await asyncio.wait_for(download_video(video_url(detail["note"]), destination), timeout=40)
            except asyncio.TimeoutError:
                media = {"state": "failed", "error": "视频下载超时，采集到的笔记与评论已保留"}
        return {"note": detail["note"], "comments": comments, "complete": complete,
                "reason": reason or "评论加载达到本次时间上限", "media": media}


async def download_video(url, destination):
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or not p.hostname.endswith((".xhscdn.com", ".xiaohongshu.com")) or p.username or p.password or p.port:
        return {"state": "failed", "error": "页面未返回受支持的视频直链"}
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    size, digest, header = 0, hashlib.sha256(), bytearray()
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False, trust_env=False) as client:
            async with client.stream("GET", url, headers={"Referer": SITE + "/"}) as response:
                response.raise_for_status()
                with path.open("wb") as file:
                    async for chunk in response.aiter_bytes(65536):
                        size += len(chunk)
                        if size > 1024 ** 3:
                            raise XhsError("视频超过 1GB 文件上限")
                        if len(header) < 32:
                            header.extend(chunk[:32 - len(header)])
                        digest.update(chunk)
                        file.write(chunk)
        if b"ftyp" not in header[:24]:
            raise XhsError("视频响应不是受支持的 MP4 文件")
        return {"state": "saved", "path": str(path.resolve()), "bytes": size, "sha256": digest.hexdigest()}
    except asyncio.CancelledError:
        path.unlink(missing_ok=True)
        raise
    except Exception:
        path.unlink(missing_ok=True)
        return {"state": "failed", "error": "视频文件下载失败，采集到的笔记与评论已保留"}
