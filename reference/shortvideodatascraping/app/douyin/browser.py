from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import re
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import httpx

from .data import HOSTS, SITE, DouyinError, media_url, normalize_comments, storage_state, target_url, video_id


API_HOSTS = {"www.douyin.com", "douyin.com", "www-hj.douyin.com", "sso.douyin.com"}
BROWSER_QUERY = set("channel update_version_code pc_client_type pc_libra_divert support_h265 support_dash cpu_core_num version_code version_name cookie_enabled screen_width screen_height browser_language browser_platform browser_name browser_version browser_online engine_name engine_version os_name os_version device_memory platform downlink effective_type round_trip_time webid uifid".split())


# Observe requests made by the official page; the page supplies its own signatures.
HYDRATION = r"""() => {
  const roots = [window._ROUTER_DATA, window.__NEXT_DATA__, window.__INITIAL_STATE__, window.SSR_RENDER_DATA];
  for (const id of ['RENDER_DATA','__NEXT_DATA__']) {
    const text = document.getElementById(id)?.textContent;
    if (text) { try { roots.push(JSON.parse(decodeURIComponent(text))); } catch {} }
  }
  const videos = [], seen = new Set(); let budget = 30000;
  const visit = (v, depth) => {
    if (!v || typeof v !== 'object' || depth > 18 || budget-- <= 0 || seen.has(v)) return;
    seen.add(v);
    if ((v.aweme_id || v.awemeId) && v.author && (v.video || v.images)) videos.push(v);
    for (const k of Object.keys(v)) visit(v[k], depth+1);
  };
  roots.forEach(v=>{
    if (typeof v === 'string') { try { v = JSON.parse(decodeURIComponent(v)); } catch {} }
    visit(v,0);
  });
  return JSON.parse(JSON.stringify(videos));
}"""
SCROLL = """comments => {
  const nodes = [...document.querySelectorAll(comments ? '[data-e2e*="comment"], [class*="comment-list"], [class*="CommentList"]' : 'main, [data-e2e="scroll-list"], #root *')];
  const el = nodes.find(e => e.scrollHeight > e.clientHeight + 100 && e.clientHeight > 100 && ['auto','scroll'].includes(getComputedStyle(e).overflowY));
  if (el) el.scrollBy(0, 850); else window.scrollBy(0, 850);
}"""


class Browser:
    def __init__(self, state=None, *, headless=True):
        self.state = state
        self.headless = headless
        self.playwright = self.browser = self.context = self.page = None
        self.packets, self.pending = [], set()
        self.last_identity_probe = 0

    async def __aenter__(self):
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise DouyinError("请安装 requirements-douyin.txt 和 Playwright Chromium", state="unavailable") from exc
        try:
            self.playwright = await async_playwright().start()
            executable = os.getenv("DOUYIN_BROWSER_EXECUTABLE")
            if not executable:
                chrome = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
                executable = str(chrome) if chrome.is_file() else None
            self.browser = await self.playwright.chromium.launch(headless=self.headless, **({"executable_path": executable} if executable else {}))
            self.context = await self.browser.new_context(storage_state=self.state, viewport={"width": 1440, "height": 1000}, locale="zh-CN", service_workers="block")
            self.page = await self.context.new_page()
            self.page.set_default_timeout(5000)
            self.page.set_default_navigation_timeout(30000)
            async def navigation_guard(route):
                request = route.request
                if request.is_navigation_request() and urlsplit(request.url).hostname not in HOSTS:
                    await route.abort()
                else:
                    await route.continue_()
            await self.context.route("**/*", navigation_guard)
            self.context.on("response", self.on_response)
            return self
        except Exception as exc:
            await self.__aexit__()
            raise DouyinError("抖音浏览器启动失败，请安装 Chromium 或设置 DOUYIN_BROWSER_EXECUTABLE", state="unavailable") from exc

    def on_response(self, response):
        p = urlsplit(response.url)
        if p.hostname not in API_HOSTS:
            return
        if not any(i in p.path for i in ("/aweme/v1/web/", "/passport/web/account/info/", "/passport/web/get_qrcode/", "/passport/web/check_qrconnect/")):
            return
        async def capture():
            try:
                data = await response.json()
                if isinstance(data, dict):
                    self.packets.append({"path": p.path, "query": parse_qs(p.query), "data": data})
                    self.packets[:] = self.packets[-500:]
            except Exception:
                pass
        task = asyncio.create_task(capture())
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)

    async def __aexit__(self, *args):
        for task in list(self.pending):
            task.cancel()
        if self.pending:
            await asyncio.gather(*self.pending, return_exceptions=True)
        for obj, method in ((self.browser, "close"), (self.playwright, "stop")):
            if obj:
                with suppress(Exception):
                    await asyncio.wait_for(getattr(obj, method)(), timeout=10)
        self.browser = self.playwright = None

    async def goto(self, url, allow_verification=False):
        self.packets.clear()
        await self.page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(2)
        try:
            await self.guard()
        except DouyinError as exc:
            if not allow_verification or exc.state != "verification":
                raise

    async def guard(self):
        if urlsplit(self.page.url).hostname not in HOSTS:
            raise DouyinError("抖音跳转到了非预期页面，请检查链接")
        if "验证码" in await self.page.title():
            raise DouyinError("抖音要求安全验证，服务器暂时无法获取二维码，请稍后重试或检查服务器网络", state="verification")
        for selector in ('#captcha_container', '[id*="captcha-verify"]', '.captcha_verify_container'):
            if await self.page.locator(selector).first.is_visible():
                raise DouyinError("抖音要求安全验证，暂时无法完成扫码登录，请稍后重试", state="verification")
        text = (await self.page.locator("body").inner_text())[:10000]
        if any(i in text for i in ("访问过于频繁", "操作频繁，请稍后", "请完成下方验证", "拖动滑块完成拼图")):
            raise DouyinError("抖音限制当前服务器访问，请稍后重试或检查服务器网络", state="verification")
        for p in self.packets[-20:]:
            code = p["data"].get("status_code")
            if code in (8, 9):
                raise DouyinError("抖音登录会话已失效，请重新登录", state="needs_login")

    def login_alive(self):
        return bool(self.page and not self.page.is_closed())

    async def open_login(self):
        await self.goto(SITE, allow_verification=True)
        for selector in ('[data-e2e="top-login-button"]', 'button:has-text("登录")', '[class*="login-button"]'):
            loc = self.page.locator(selector).first
            if await loc.is_visible():
                with suppress(Exception):
                    await loc.click(timeout=2500)
                break
        return "请在浏览器中使用抖音 App 扫码或手机号登录；完成后将自动保存会话"

    async def qr(self):
        await self.open_login()
        for step in range(40):
            try:
                await self.guard()
            except DouyinError as exc:
                if exc.state != "verification":
                    raise
                # The official page can briefly show a verification intermediate
                # document while initializing. Wait for ordinary navigation only.
                await asyncio.sleep(.5)
                continue
            for packet in reversed(self.packets):
                if "/passport/web/get_qrcode/" not in packet["path"]:
                    continue
                data = packet["data"].get("data") or {}
                encoded = data.get("qrcode")
                if isinstance(encoded, str):
                    with suppress(ValueError):
                        png = base64.b64decode(encoded.removeprefix("data:image/png;base64,"), validate=True)
                        if png.startswith(b"\x89PNG\r\n\x1a\n"):
                            return png
            for selector in ('[class*="qrcode"] canvas', '[class*="qrcode"] img', '[class*="qrCode"] img', 'img[alt*="二维码"]'):
                loc = self.page.locator(selector).first
                if await loc.is_visible():
                    return await loc.screenshot()
            # Current Douyin uses hashed CSS class names for the login image.
            # Locate it relative to the visible scan-login label, never an app advert.
            for label in await self.page.get_by_text("扫码登录", exact=True).all():
                if not await label.is_visible():
                    continue
                for parent in ("..", "../..", "../../.."):
                    for image in await label.locator("xpath=" + parent).locator('img[src^="data:image/"]').all():
                        box = await image.bounding_box()
                        if box and 100 <= box["width"] <= 350 and abs(box["width"] - box["height"]) < 5:
                            return await image.screenshot(type="png")
            if step in (6, 15, 25):
                for button in await self.page.get_by_text("登录", exact=True).all():
                    if await button.is_visible():
                        with suppress(Exception):
                            await button.click(timeout=1200)
                        break
            await asyncio.sleep(.5)
        await self.guard()
        raise DouyinError("平台登录页未提供二维码，请检查服务器网络后刷新重试")

    async def identity(self):
        # A visitor cookie is not proof of login; require the official self-user response.
        storage_state(await self.context.storage_state())
        if time.monotonic() - self.last_identity_probe > 12:
            self.last_identity_probe = time.monotonic()
            # The home page does not always request self-profile after a QR login.
            # Use the page's fetch, including the site's installed request hooks.
            with suppress(Exception):
                data = await asyncio.wait_for(self.page.evaluate("""async () => {
                  const r = await fetch('/aweme/v1/web/user/profile/self/?aid=6383&device_platform=webapp',
                    {credentials:'include', signal:AbortSignal.timeout(7000)});
                  return await r.json();
                }"""), timeout=10)
                if isinstance(data, dict):
                    self.packets.append({"path": "/aweme/v1/web/user/profile/self/", "query": {}, "data": data})
        for p in reversed(self.packets):
            data, path = p["data"], p["path"]
            if data.get("status_code", 0) != 0:
                continue
            if "/user/profile/self/" in path:
                user = data.get("user") or {}
                if user.get("uid") and str(user["uid"]) != "0":
                    return {"user_id": str(user["uid"]), "nickname": str(user.get("nickname") or "")}
            if "/passport/web/account/info/" in path and data.get("message") == "success":
                user = data.get("data") or {}
                if user.get("user_id"):
                    return {"user_id": str(user["user_id"]), "nickname": str(user.get("screen_name") or "")}
        raise DouyinError("尚未确认抖音登录身份，请完成登录后点击检测并保存", state="needs_login")

    async def check(self):
        await self.goto(SITE)
        for _ in range(10):
            try:
                user = await self.identity()
                return {"identity": user, "storage": await self.context.storage_state()}
            except (DouyinError, ValueError):
                await asyncio.sleep(1)
        raise DouyinError("抖音未返回当前登录身份，请检查官网是否正常加载后重新检测", state="unchecked", retryable=True)

    async def videos(self):
        values = []
        def visit(obj, depth=0):
            if depth > 12:
                return
            if isinstance(obj, dict):
                if obj.get("aweme_id") and (obj.get("video") or obj.get("images")) and obj.get("author"):
                    values.append(obj)
                    return
                for key in ("data", "aweme_list", "aweme_detail", "aweme_info", "aweme_mix_info", "items"):
                    if key in obj:
                        visit(obj[key], depth + 1)
            elif isinstance(obj, list):
                for v in obj:
                    visit(v, depth + 1)
        for packet in self.packets:
            if any(i in packet["path"] for i in ("/search/", "/aweme/post/", "/aweme/detail/")):
                visit(packet["data"])
        values.extend(await self.page.evaluate(HYDRATION) or [])
        return {str(v.get("aweme_id") or v.get("awemeId")): v for v in values}

    async def discover(self, task):
        if task.kind == "keyword":
            # Search uses the site's client router. A fresh deep-link document
            # request can hit a verification interstitial even with a valid login.
            await self.goto(SITE)
            search = self.page.locator('input[data-e2e="searchbar-input"], input[placeholder*="搜索"]').first
            await search.wait_for(state="visible", timeout=15000)
            await search.fill(task.target)
            self.packets.clear()
            await search.press("Enter")
            await asyncio.sleep(2)
            if self.context.pages[-1] != self.page:
                self.page = self.context.pages[-1]
                await self.page.wait_for_load_state("domcontentloaded")
        else:
            await self.goto(target_url(task.target, "creator"))
        found, start, last_change, exhausted = {}, time.monotonic(), time.monotonic(), False
        while time.monotonic() - start < 70:
            await self.guard()
            for identity, raw in (await self.videos()).items():
                if identity not in found:
                    found[identity] = {"id": identity, "url": f"{SITE}/{'note' if raw.get('images') else 'video'}/{identity}"}
                    last_change = time.monotonic()
            paths = ("/search/",) if task.kind == "keyword" else ("/aweme/post/",)
            listing = [p["data"] for p in self.packets if any(i in p["path"] for i in paths)]
            exhausted = bool(listing and listing[-1].get("has_more") in (0, False))
            if len(found) >= task.max_videos or (exhausted and (found or listing)):
                return {"queue": list(found.values())[:task.max_videos], "complete": True, "reason": "达到作品数量上限" if len(found) >= task.max_videos else "官方列表已结束"}
            if found and time.monotonic() - last_change > 12:
                break
            await self.page.evaluate(SCROLL, False)
            await asyncio.sleep(1.5)
        if not found:
            raise DouyinError("抖音列表未加载出作品，请在浏览器检查登录、网络及验证状态", retryable=True)
        return {"queue": list(found.values()), "complete": False, "reason": "页面未继续加载，已保存当前可见作品，无法确认列表完整性"}

    def comments(self, identity, task):
        raw, packets = [], []
        for p in self.packets:
            if "/comment/list/" not in p["path"]:
                continue
            q = p["query"]
            if (q.get("aweme_id") or q.get("item_id") or [""])[0] != identity:
                continue
            packets.append(p)
            for c in p["data"].get("comments") or []:
                if str(c.get("aweme_id") or identity) == identity:
                    if "/reply/" in p["path"] and str(c.get("reply_id") or "0") == "0":
                        c = {**c, "reply_id": (q.get("comment_id") or [""])[0]}
                    raw.append(c)
        return normalize_comments(raw, task.max_comments, task.replies), packets

    async def page_api(self, path, params):
        identity = str(params.get("aweme_id") or params.get("item_id") or "")
        common = {}
        for packet in reversed(self.packets):
            q = packet["query"]
            if "/comment/list/" in packet["path"] and (q.get("aweme_id") or q.get("item_id") or [""])[0] == identity and "browser_name" in q:
                common = {k: v[0] for k, v in q.items() if k in BROWSER_QUERY and v}
                break
        # Reuse the browser metadata emitted by this page, without replaying an
        # old signature. The official fetch hooks sign the new query themselves.
        query = {"device_platform": "webapp", "aid": 6383, **common, **params}
        url = path + "?" + urlencode(query)
        expand = None
        if path == "/aweme/v1/web/comment/list/reply/" and re.fullmatch(r"\d+", str(params.get("comment_id", ""))):
            cid = params["comment_id"]
            comment = next((c for p in reversed(self.packets) if p["path"] == "/aweme/v1/web/comment/list/"
                            for c in p["data"].get("comments") or [] if str(c.get("cid")) == cid), None)
            if comment and str(comment.get("text") or "").strip():
                card = self.page.locator('[data-e2e="comment-item"]').filter(has_text=comment["text"][:80])
                nickname = (comment.get("user") or {}).get("nickname")
                if nickname:
                    card = card.filter(has_text=nickname)
                # Refuse ambiguous text matches; response correlation also
                # requires the requested video and root-comment IDs.
                if await card.count() == 1:
                    button = card.get_by_text(re.compile(r"展开.*回复|更多回复")).first
                    if await button.count():
                        expand = button

        def matches(response):
            p = urlsplit(response.url)
            q = parse_qs(p.query)
            expected = {"item_id": identity, "comment_id": params["comment_id"]} if expand is not None else query
            return p.hostname in API_HOSTS and p.path == path and all(q.get(k) == [str(v)] for k, v in expected.items())

        # The site's request hooks can reroute to www-hj and leave the fetch
        # promise pending after a successful reply response. Read the network
        # response directly, while still letting the official page sign it.
        try:
            async with self.page.expect_response(matches, timeout=16000) as pending:
                if expand is not None:
                    # Let the page manage its reply cursor and client state.
                    await expand.click(timeout=5000)
                else:
                    await asyncio.wait_for(self.page.evaluate("""url => {
                      void fetch(url, {credentials:'include', signal:AbortSignal.timeout(12000)}).catch(() => {});
                    }""", url), timeout=5)
            response = await pending.value
        except Exception as exc:
            raise DouyinError("抖音评论接口未继续返回，请稍后重试", retryable=True) from exc
        if response.status in (403, 429):
            raise DouyinError("抖音评论接口限制访问，请稍后在浏览器检查", state="verification")
        try:
            data = await asyncio.wait_for(response.json(), timeout=12)
        except Exception as exc:
            raise DouyinError("抖音评论接口未返回有效数据，请稍后重试", retryable=True) from exc
        if isinstance(data, dict) and data.get("status_code") in (8, 9):
            raise DouyinError("抖音登录会话已失效，请重新登录", state="needs_login")
        if not isinstance(data, dict) or data.get("status_code") != 0:
            raise DouyinError("抖音评论接口未返回有效数据，请稍后重试", retryable=True)
        return data

    async def read_comments(self, identity, task):
        """Page-signed, read-only pagination; no independent signing implementation."""
        roots, seen, cursor, deadline = [], set(), 0, time.monotonic() + 65
        reply_failed = False
        reason = "评论分页未结束，已保留读取到的内容"
        values = lambda: normalize_comments(roots, task.max_comments, task.replies)
        while time.monotonic() < deadline:
            try:
                page = await self.page_api("/aweme/v1/web/comment/list/", {"aweme_id": identity, "cursor": cursor, "count": 20})
            except (DouyinError, asyncio.TimeoutError):
                if roots:
                    return values(), False, "评论接口未继续返回，已保留读取到的内容"
                raise
            if not isinstance(page.get("comments"), list):
                raise DouyinError("抖音评论响应结构已变化", retryable=True)
            for raw in page["comments"]:
                cid = str(raw.get("cid") or "")
                if not cid or cid in seen or str(raw.get("aweme_id") or identity) != identity:
                    continue
                seen.add(cid)
                root = {**raw, "reply_comment": list(raw.get("reply_comment") or [])}
                roots.append(root)
                if len(values()) >= task.max_comments:
                    return values(), not reply_failed, "已达评论上限，但部分回复读取失败" if reply_failed else "达到评论数量上限（含回复）"
                if task.replies:
                    reply_cursor, reply_seen = 0, set()
                    wanted = int(root.get("reply_comment_total") or 0)
                    while not reply_failed and len({str(i.get('cid')) for i in root["reply_comment"]}) < wanted and time.monotonic() < deadline:
                        await asyncio.sleep(1)
                        try:
                            replies = await self.page_api("/aweme/v1/web/comment/list/reply/", {"item_id": identity, "comment_id": cid, "cursor": reply_cursor, "count": 3, "item_type": 0, "cut_version": 1, "channel": "channel_pc_web"})
                        except (DouyinError, asyncio.TimeoutError):
                            reply_failed = True
                            break
                        for child in replies.get("comments") or []:
                            root["reply_comment"].append({**child, "reply_id": cid})
                        if len(values()) >= task.max_comments:
                            return values(), True, "达到评论数量上限（含回复）"
                        if replies.get("has_more") in (0, False):
                            break
                        next_reply = replies.get("cursor")
                        if next_reply is None or next_reply == reply_cursor or str(next_reply) in reply_seen:
                            return values(), False, "回复分页未继续前进，已保留读取到的内容"
                        reply_seen.add(str(next_reply))
                        reply_cursor = next_reply
                if time.monotonic() >= deadline:
                    return values(), False, reason
            if page.get("has_more") in (0, False):
                missing = task.replies and any(len({str(i.get('cid')) for i in r['reply_comment']}) < int(r.get('reply_comment_total') or 0) for r in roots)
                return values(), not missing, "部分回复未返回，已保留读取到的内容" if missing else "官方评论列表已结束"
            next_cursor = page.get("cursor")
            if next_cursor is None or next_cursor == cursor:
                return values(), False, reason
            cursor = next_cursor
            await asyncio.sleep(1)
        return values(), False, reason

    async def detail(self, url, task, temporary):
        await self.goto(target_url(url))
        supplied, resolved = video_id(url), video_id(self.page.url)
        if supplied and resolved and supplied != resolved:
            raise DouyinError("抖音跳转后的作品 ID 与指定目标不同，停止采集")
        expected = supplied or resolved
        raw = None
        for _ in range(20):
            raw = (await self.videos()).get(expected)
            if raw:
                break
            await self.guard()
            await asyncio.sleep(.5)
        if not raw:
            raise DouyinError("未读取到目标作品详情，可能已删除、不可见或需要登录", retryable=True)
        complete, reason, comments = not task.max_comments, "未要求采集评论", []
        if task.max_comments:
            # Allow the hydrated player to emit its initial comment request;
            # reply calls require its current browser parameters.
            for _ in range(30):
                if any(p["path"] == "/aweme/v1/web/comment/list/" and p["query"].get("aweme_id") == [expected] for p in self.packets):
                    break
                await asyncio.sleep(.5)
            comments, complete, reason = await self.read_comments(expected, task)
        media = {}
        if task.download:
            if raw.get("images"):
                media = {"state": "not_applicable", "error": "图文作品已保存图片地址"}
            else:
                try:
                    media = await download(media_url(raw), temporary)
                except asyncio.CancelledError:
                    Path(temporary).unlink(missing_ok=True)
                    raise
                except Exception:
                    Path(temporary).unlink(missing_ok=True)
                    media = {"state": "failed", "error": "视频下载失败，媒体地址可能过期或不可访问"}
        return {"video": raw, "comments": comments, "complete": complete, "reason": reason, "media": media}


def allowed_media(url):
    p = urlsplit(url)
    host = p.hostname or ""
    return p.scheme == "https" and not p.username and not p.password and not p.port and any(host == d or host.endswith("." + d) for d in ("douyinvod.com", "douyin.com", "bytecdn.cn", "byteimg.com", "pstatp.com", "snssdk.com"))


async def download(url, destination):
    limit = int(os.getenv("DOUYIN_MAX_DOWNLOAD_MB", "250")) * 1024 * 1024
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=40, trust_env=False, headers={"Referer": SITE + "/"}) as client:
        for _ in range(6):
            if not allowed_media(url):
                raise DouyinError("媒体域名不受支持")
            async with client.stream("GET", url) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    continue
                response.raise_for_status()
                if int(response.headers.get("content-length", "0")) > limit:
                    raise DouyinError("视频超过下载大小上限")
                digest, size, prefix = hashlib.sha256(), 0, b""
                with path.open("wb") as handle:
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > limit:
                            raise DouyinError("视频超过下载大小上限")
                        if len(prefix) < 32:
                            prefix += chunk[:32 - len(prefix)]
                        digest.update(chunk)
                        handle.write(chunk)
                if size < 32 or prefix[4:8] != b"ftyp":
                    raise DouyinError("下载响应不是 MP4 视频")
                return {"state": "saved", "path": str(path.resolve()), "bytes": size, "sha256": digest.hexdigest()}
    raise DouyinError("媒体重定向过多")
