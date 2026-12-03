from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from .data import HOSTS, SITE, KuaishouError, media_url, normalize_comments, storage_state, target_url, video_id

LOGIN_HOSTS = HOSTS | {"passport.kuaishou.com", "id.kuaishou.com"}
LOGIN_SID = "kuaishou.server.web"
# The passport page only permits specific STS callback paths. The content
# service does not always supply stsUrl in its QR callback response.
LOGIN_CALLBACK = SITE + "/rest/infra/sts"


def login_url():
    return "https://passport.kuaishou.com/pc/account/login?" + urlencode({
        "sid": LOGIN_SID, "callback": LOGIN_CALLBACK, "redirectURL": SITE + "/new-reco",
    })

# Only read responses produced by the actual website. No copied signing code.
SCROLL = """() => {
 const els = [...document.querySelectorAll('[class*=comment], [class*=scroll]')]
   .filter(e => e.clientHeight > 100 && e.scrollHeight > e.clientHeight + 20);
 for (const e of els) e.scrollBy(0, 800);
 window.scrollBy(0, 900);
}"""


class Browser:
    def __init__(self, state=None, *, headless=True):
        self.state, self.headless = state, headless
        self.playwright = self.browser = self.context = self.page = None
        self.records, self.pending = [], set()
        self.error = None
        self.scan_phase = ""
        self.scan_identity = None
        self.scan_service_token = ""
        self.scan_error = None

    async def __aenter__(self):
        try:
            from playwright.async_api import async_playwright
            self.playwright = await async_playwright().start()
            executable = os.getenv("KUAISHOU_BROWSER_EXECUTABLE")
            self.browser = await self.playwright.chromium.launch(headless=self.headless, **({"executable_path": executable} if executable else {}))
            self.context = await self.browser.new_context(storage_state=self.state, viewport={"width": 1440, "height": 1000}, locale="zh-CN", service_workers="block")
            self.page = await self.context.new_page()
            async def navigation_guard(route):
                if route.request.is_navigation_request() and route.request.frame == self.page.main_frame and urlsplit(route.request.url).hostname not in LOGIN_HOSTS:
                    await route.abort()
                else:
                    await route.continue_()
            await self.page.route("**/*", navigation_guard)
            self.page.on("response", self.on_response)
            self.page.set_default_timeout(10000)
            self.page.set_default_navigation_timeout(30000)
            return self
        except Exception as exc:
            await self.__aexit__()
            raise KuaishouError("快手浏览器启动失败，请安装 requirements-kuaishou.txt 和 Chromium，或设置 KUAISHOU_BROWSER_EXECUTABLE", state="unavailable") from exc

    async def __aexit__(self, *args):
        for task in list(self.pending):
            task.cancel()
        if self.pending:
            await asyncio.gather(*self.pending, return_exceptions=True)
        if self.browser:
            with suppress(Exception):
                await self.browser.close()
            self.browser = None
        if self.playwright:
            with suppress(Exception):
                await self.playwright.stop()
            self.playwright = None

    def on_response(self, response):
        p = urlsplit(response.url)
        if p.hostname in ("id.kuaishou.com", "passport.kuaishou.com") and p.path in (
            "/rest/c/infra/ks/qr/start", "/rest/c/infra/ks/qr/scanResult", "/rest/c/infra/ks/qr/acceptResult",
            "/pass/kuaishou/login/qr/callback",
        ):
            task = asyncio.create_task(self.capture_login(response, p.path))
            self.pending.add(task)
            task.add_done_callback(self.pending.discard)
            return
        if p.hostname not in HOSTS or not ("/graphql" in p.path or "/rest/" in p.path):
            return
        task = asyncio.create_task(self.capture(response))
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)

    async def capture_login(self, response, path):
        try:
            data = await response.json()
            if not isinstance(data, dict) or data.get("result") != 1:
                return
            if path.endswith("/scanResult"):
                self.scan_phase = "scanned"
            elif path.endswith("/acceptResult"):
                self.scan_phase = "confirmed"
            elif path.endswith("/login/qr/callback"):
                # The raw callback can omit sid; the official SDK defaults it
                # from the request. Bind the result to that same web service.
                requested = parse_qs(response.request.post_data or "").get("sid", [])
                sid = data.get("sid") or (requested[0] if len(requested) == 1 else "")
                if sid != LOGIN_SID:
                    self.scan_error = KuaishouError("快手返回的登录会话不属于网页版，请刷新二维码", state="needs_login")
                    return
                identity = data.get("userId")
                token = data.get(LOGIN_SID + "_st")
                if identity and isinstance(token, str) and token:
                    self.scan_identity = {"user_id": str(identity), "nickname": "快手账号"}
                    self.scan_service_token = token
                self.scan_phase = "syncing"
        except Exception:
            # Browser navigation can cancel an obsolete response during refresh.
            return

    def login_message(self):
        return {"waiting": "等待快手 App 扫码", "scanned": "已扫码，请在手机上确认登录", "confirmed": "手机已确认，正在建立快手网页会话…", "syncing": "手机已确认，正在同步登录状态…"}.get(self.scan_phase, "等待快手 App 扫码并确认登录")

    async def qr_identity(self):
        # Confirmed passport identity plus the matching web STS cookie is
        # sufficient login proof even if the feed later refuses content access.
        state = await self.context.storage_state()
        if self.scan_identity and self.scan_service_token:
            cleaned = storage_state(state)
            if any(c["name"] == LOGIN_SID + "_st" and hmac.compare_digest(c["value"].encode(), self.scan_service_token.encode()) for c in cleaned["cookies"]):
                return self.scan_identity
        await self.guard()
        return await self.identity()

    async def capture(self, response):
        try:
            data = await response.json()
            request = response.request
            try:
                params = request.post_data_json or {}
            except Exception:
                params = {}
            self.ingest(data, params if isinstance(params, dict) else {}, urlsplit(response.url).path)
        except Exception:
            # Non-JSON resources and navigation cancellations are expected.
            pass

    def ingest(self, data, params=None, path=""):
        """Keep precise Python integer IDs from JSON; do not round-trip through JS."""
        if not isinstance(data, dict):
            return
        params = params or {}
        if data.get("result") in (401, 1001, 109):
            self.error = KuaishouError("快手会话已失效，请重新登录", state="needs_login")
        blocks = data.get("data") if isinstance(data.get("data"), dict) else data
        for name, block in blocks.items():
            if name.startswith("vision") and isinstance(block, dict):
                self.records.append((name, block, params.get("variables") or {}))
        if "rootCommentsV2" in data or "subCommentsV2" in data:
            self.records.append(("replies" if "subCommentsV2" in data else "comments", data, params))
        if "/comment/" in path and data.get("result") not in (None, 1):
            self.error = KuaishouError("快手评论接口未返回成功结果，请检查会话或人工验证", state="verification")
        if len(self.records) > 500:
            self.records = self.records[-500:]

    async def goto(self, url):
        self.records, self.error = [], None
        await self.page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(1)
        await self.guard()

    async def guard(self, require_login=False):
        if self.scan_error:
            raise self.scan_error
        if urlsplit(self.page.url).hostname not in LOGIN_HOSTS:
            raise KuaishouError("快手分享链接跳转到了非预期页面")
        body = (await self.page.locator("body").inner_text())[:16000]
        if "跳转地址不合法" in body or "跳转地址校验失败" in body:
            raise KuaishouError("快手未接受登录回跳地址，请刷新二维码或使用本机辅助登录", state="verification")
        # Some network environments receive a raw rejection object even at HTTP 200.
        if body.strip().startswith("{"):
            with suppress(ValueError):
                rejected = json.loads(body)
                if rejected.get("result") != 1:
                    raise KuaishouError("快手网页访问异常（result: " + str(rejected.get("result")) + "），请在浏览器确认网页可正常打开后重新检测", state="verification")
        challenge = self.page.locator('#captcha, [class*="captcha-wrapper"], [class*="verify-container"]')
        if (await challenge.count() and await challenge.first.is_visible()) or any(x in body for x in ("访问过于频繁", "请完成安全验证", "拖动滑块", "网络环境存在风险")):
            raise KuaishouError("快手要求安全验证，暂时无法获取二维码，请稍后重试或检查服务器网络", state="verification")
        if self.error:
            raise self.error
        if require_login:
            try:
                storage_state(await self.context.storage_state())
            except ValueError as exc:
                raise KuaishouError("快手登录会话缺失，请先登录", state="needs_login") from exc

    async def identity(self):
        state = storage_state(await self.context.storage_state())
        if self.scan_identity and self.scan_service_token:
            # The official QR callback identifies the user. The official STS
            # redirect must install that exact web service token before saving.
            if any(c["name"] == LOGIN_SID + "_st" and hmac.compare_digest(c["value"].encode(), self.scan_service_token.encode()) for c in state["cookies"]):
                return self.scan_identity
        if self.scan_phase and urlsplit(self.page.url).hostname in ("passport.kuaishou.com", "id.kuaishou.com"):
            # Do not navigate away while the official SDK completes its STS redirect.
            raise KuaishouError(self.login_message(), state="needs_login")
        if urlsplit(self.page.url).hostname == "passport.kuaishou.com":
            # A passport cookie alone does not establish the content site's identity.
            # After phone confirmation, let the official site restore its session.
            await self.goto(SITE + "/new-reco")
        # The header's own profile link is distinct from author links in the feed.
        user = await self.page.evaluate("""() => {
          const header = document.querySelector('header, .header, [class*=header-container]');
          if (!header) return null;
          const link = [...header.querySelectorAll('a[href*="/profile/"]')].find(a => a.querySelector('img'));
          if (!link) return null;
          return {url: link.href, nickname: link.querySelector('img')?.alt || link.textContent?.trim() || ''};
        }""")
        identity = ""
        if user:
            match = re.fullmatch(r"/profile/([A-Za-z0-9_-]+)/*", urlsplit(user.get("url", "")).path)
            identity = match.group(1) if match else ""
        if not identity:
            raise KuaishouError("尚未从快手网页确认当前账号身份，请完成登录并等待头像显示", state="needs_login")
        return {"user_id": identity, "nickname": user.get("nickname") or "快手账号"}

    async def check(self):
        await self.goto(SITE + "/new-reco")
        for _ in range(15):
            await self.guard(require_login=True)
            try:
                return {"identity": await self.identity(), "storage": await self.context.storage_state()}
            except KuaishouError:
                await asyncio.sleep(1)
        raise KuaishouError("无法确认快手登录身份，请重新扫码", state="needs_login")

    def login_alive(self):
        return bool(self.browser and self.browser.is_connected() and self.page and not self.page.is_closed())

    async def show_login(self):
        buttons = self.page.get_by_text("登录", exact=True)
        if await buttons.count() and await buttons.first.is_visible():
            await buttons.first.click()

    async def open_login(self):
        try:
            await self.goto(SITE + "/new-reco")
            await self.show_login()
        except KuaishouError as exc:
            if exc.state != "verification":
                raise
            # A content page can refuse a guest session. Keep the official
            # passport page available for the person to log in and verify.
            self.scan_phase = "waiting"
            await self.goto(login_url())
        await self.page.bring_to_front()
        return "请在打开的浏览器中登录快手，完成后自动加密保存会话"

    async def qr(self):
        self.scan_phase = "waiting"
        await self.goto(login_url())
        image = self.page.locator('img[alt="qrcode"], .qrcode-img img, [class*="qrcode"] canvas, [class*="qrcode"] img')
        for step in range(35):
            await self.guard()
            if await image.count() and await image.first.is_visible():
                loaded = await image.first.evaluate("el=>el.tagName==='CANVAS'||(el.complete&&el.naturalWidth>0)")
                if loaded:
                    return await image.first.screenshot(type="png")
            switch = self.page.locator('.platform-switch-pc').first
            if await switch.is_visible():
                # The text is a tooltip outside the clickable triangular corner.
                with suppress(Exception):
                    await switch.click(position={"x": 32, "y": 8}, timeout=1500)
            elif step in (4, 12, 24):
                label = self.page.get_by_text("扫码登录", exact=True).first
                if await label.is_visible():
                    with suppress(Exception):
                        await label.click(timeout=1500)
            await asyncio.sleep(.5)
        raise KuaishouError("快手登录页暂未提供二维码，请刷新或使用本机辅助登录")

    def listing(self, operation):
        found, ended, valid = {}, False, False
        for name, block, _ in self.records:
            if name != operation:
                continue
            if block.get("result") not in (None, 1):
                raise KuaishouError("快手作品列表返回错误，请重新检测账号", state="verification")
            feeds = block.get("feeds")
            if not isinstance(feeds, list):
                continue
            valid = True
            for item in feeds:
                photo = item.get("photo") or {}
                identity = str(photo.get("id") or "")
                if re.fullmatch(r"[A-Za-z0-9_-]{1,100}", identity):
                    found[identity] = {"id": identity, "url": SITE + "/short-video/" + identity}
            ended = block.get("pcursor") == "no_more" or block.get("hasMore") is False
        return list(found.values()), ended, valid

    async def discover(self, task):
        url = SITE + "/search/video?" + urlencode({"searchKey": task.target}) if task.kind == "keyword" else task.target
        await self.goto(url)
        await self.guard(require_login=True)
        operation = "visionSearchPhoto" if task.kind == "keyword" else "visionProfilePhotoList"
        previous, stagnant, started = -1, 0, time.monotonic()
        queue = []
        for _ in range(65):
            queue, ended, valid = self.listing(operation)
            if len(queue) >= task.max_videos:
                return {"queue": queue[:task.max_videos], "complete": True, "reason": "已达到作品数量上限"}
            if ended and valid:
                return {"queue": queue, "complete": True, "reason": "快手列表已返回结束"}
            if queue:
                stagnant = stagnant + 1 if previous == len(queue) else 0
                if stagnant >= 5:
                    break
                await self.page.evaluate(SCROLL)
            elif time.monotonic() - started > 30:
                raise KuaishouError("快手未返回可解析的作品列表，请检查会话或页面适配", retryable=True)
            previous = len(queue)
            await asyncio.sleep(1.2)
            await self.guard(require_login=True)
        return {"queue": queue, "complete": False, "reason": "作品列表停止增长，未确认末页"}

    def comment_snapshot(self, identity, limit, replies):
        roots, children, roots_end, replies_end = {}, {}, False, set()
        for name, block, params in self.records:
            if str(params.get("photoId") or "") != identity:
                continue
            if name in ("comments", "visionCommentList"):
                for item in block.get("rootCommentsV2", block.get("rootComments", [])) or []:
                    key = str(item.get("comment_id") or item.get("commentId") or "")
                    if key:
                        roots[key] = item
                roots_end = block.get("pcursorV2", block.get("pcursor")) == "no_more"
            elif name in ("replies", "visionSubCommentList"):
                root = str(params.get("rootCommentId") or "")
                values = children.setdefault(root, {})
                for item in block.get("subCommentsV2", block.get("subComments", [])) or []:
                    key = str(item.get("comment_id") or item.get("commentId") or "")
                    if key:
                        values[key] = {**item, "rootCommentId": root}
                if block.get("pcursorV2", block.get("pcursor")) == "no_more":
                    replies_end.add(root)
        items = []
        pending = False
        for root, raw in roots.items():
            embedded = raw.get("subCommentsV2") or raw.get("subComments") or []
            items.append({**raw, "subComments": embedded + list(children.get(root, {}).values())})
            has_children = raw.get("hasSubComments") or raw.get("subCommentCount") or raw.get("commentCount")
            if replies and has_children and root not in replies_end:
                pending = True
        comments = normalize_comments(items, limit, replies)
        return comments, roots_end and not pending

    async def expand_replies(self):
        buttons = self.page.get_by_text(re.compile(r"^(?:展开|查看).*(?:回复|条回复)|^更多回复"))
        for handle in (await buttons.element_handles())[:8]:
            try:
                if await handle.is_visible():
                    await handle.click(timeout=1200)
                    await asyncio.sleep(.2)
            except Exception:
                pass
            finally:
                with suppress(Exception):
                    await handle.dispose()

    async def detail(self, url, task, destination):
        await self.goto(target_url(url))
        await self.guard(require_login=True)
        identity = video_id(self.page.url)
        if not identity:
            raise KuaishouError("短链接未解析到快手作品详情，请使用浏览器中的完整作品链接")
        detail, comments, complete, reason = None, [], not task.max_comments, "本任务仅采集作品"
        previous, stagnant = -1, 0
        for step in range(80):
            for name, block, params in self.records:
                if name == "visionVideoDetail" and str((block.get("photo") or {}).get("id") or "") == identity:
                    detail = block
            if detail:
                comments, ended = self.comment_snapshot(identity, task.max_comments, task.replies)
                if not task.max_comments:
                    break
                if len(comments) >= task.max_comments or ended:
                    complete, reason = True, "已达到评论上限（含回复）" if len(comments) >= task.max_comments else "评论及所选回复已返回结束"
                    break
                stagnant = stagnant + 1 if previous == len(comments) else 0
                previous = len(comments)
                if stagnant >= 8:
                    reason = "评论停止增长，部分评论或回复尚未确认结束"
                    break
                if task.replies:
                    await self.expand_replies()
                await self.page.evaluate(SCROLL)
            elif step >= 25:
                raise KuaishouError("快手未返回可解析的作品详情，作品可能不可见或页面接口已变化")
            await asyncio.sleep(1)
            await self.guard(require_login=True)
        if not detail:
            raise KuaishouError("快手作品详情未加载")
        media = {}
        if task.download:
            try:
                media = await asyncio.wait_for(download_video(media_url(detail), destination), timeout=40)
            except asyncio.TimeoutError:
                Path(destination).unlink(missing_ok=True)
                media = {"state": "failed", "error": "视频下载超时，作品及评论已保留"}
        return {"video": detail, "comments": comments, "complete": complete, "reason": reason, "media": media}


async def download_video(url, destination):
    import hashlib
    import httpx
    p = urlsplit(url)
    hosts = (".kwai.net", ".kwaicdn.com", ".kuaishou.com", ".gifshow.com", ".ksyuncdn.com", ".kwaivod.com", ".ksapisrv.com", ".yximgs.com", ".kwimgs.com")
    if p.scheme not in ("http", "https") or not p.hostname or not p.hostname.endswith(hosts) or p.username or p.password or p.port:
        return {"state": "failed", "error": "页面未返回受支持的快手视频直链"}
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    size, digest, header = 0, hashlib.sha256(), bytearray()
    try:
        async with httpx.AsyncClient(timeout=35, follow_redirects=False, trust_env=False) as client:
            async with client.stream("GET", url, headers={"Referer": SITE + "/"}) as response:
                response.raise_for_status()
                with path.open("wb") as file:
                    async for chunk in response.aiter_bytes(65536):
                        size += len(chunk)
                        if size > 1024 ** 3:
                            raise KuaishouError("视频超过 1GB 文件上限")
                        if len(header) < 32:
                            header.extend(chunk[:32 - len(header)])
                        digest.update(chunk)
                        file.write(chunk)
        if b"ftyp" not in header[:24]:
            raise KuaishouError("视频响应不是 MP4 文件")
        return {"state": "saved", "path": str(path.resolve()), "bytes": size, "sha256": digest.hexdigest()}
    except asyncio.CancelledError:
        path.unlink(missing_ok=True)
        raise
    except Exception:
        path.unlink(missing_ok=True)
        return {"state": "failed", "error": "视频下载失败，作品及评论已保留"}
