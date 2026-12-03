from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path
from urllib.parse import quote, urlencode, urljoin, urlsplit

import httpx

from .data import BiliError, platform_url, target, video_ref

# Public web WBI parameter encoding. See docs/B站模块开发与验收.md for sources.
MIXIN = (46,47,18,2,53,8,23,32,15,50,10,31,58,3,45,35,27,43,5,49,33,9,42,19,29,28,14,39,12,38,41,13,37,48,7,16,24,55,40,61,26,17,0,1,60,51,30,4,22,25,54,21,56,59,6,63,57,62,11,36,20,34,44,52)


def sign(params, img, sub, now=None):
    source = img + sub
    if len(source) < 64:
        raise BiliError("平台签名配置无效，请稍后重试", retryable=True)
    key = "".join(source[i] for i in MIXIN)[:32]
    values = {str(k): "".join(c for c in str(v) if c not in "!'()*") for k, v in params.items()}
    values["wts"] = str(int(time.time() if now is None else now))
    query = urlencode(sorted(values.items()), quote_via=quote, safe="")
    return {**values, "w_rid": hashlib.md5((query + key).encode()).hexdigest()}


def media_url(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port or not any(host.endswith("." + domain) or host == domain for domain in ("bilivideo.com", "bilivideo.cn", "bilivideo.net", "bilibili.com")):
        raise BiliError("平台返回的视频地址不在支持的媒体域名内")
    return url


class Client:
    _keys = None

    def __init__(self, state=None, interval=0, transport=None, media_transport=None):
        self.http = httpx.AsyncClient(timeout=30, trust_env=False, follow_redirects=False, transport=transport,
                                     headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36", "Referer": "https://www.bilibili.com/"})
        for name, value in (state or {}).items():
            self.http.cookies.set(name, value, domain=".bilibili.com", path="/")
        self.interval, self.last_request = interval, 0
        self.media_transport = media_transport

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.http.aclose()

    def state(self):
        return {c.name: c.value for c in self.http.cookies.jar if c.domain.lstrip(".") == "bilibili.com" or c.domain.endswith(".bilibili.com")}

    async def pace(self):
        await asyncio.sleep(max(0, self.last_request + self.interval - time.monotonic()))
        self.last_request = time.monotonic()

    async def request(self, path, params=None, *, signed=False, passport=False, guest_nav=False):
        if signed:
            if not Client._keys or Client._keys[0] < time.time() - 3600:
                nav = await self.request("/x/web-interface/nav", guest_nav=True)
                image = nav.get("wbi_img") or {}
                try:
                    keys = [Path(urlsplit(image[k]).path).stem for k in ("img_url", "sub_url")]
                except (KeyError, TypeError):
                    raise BiliError("平台未返回签名配置", retryable=True) from None
                Client._keys = (time.time(), *keys)
            params = sign(params or {}, *Client._keys[1:])
        await self.pace()
        try:
            url = ("https://passport.bilibili.com" if passport else "https://api.bilibili.com") + path
            if signed:
                # Keep the exact percent encoding hashed above (%20, never '+').
                url += "?" + urlencode(sorted(params.items()), quote_via=quote, safe="")
            response = await self.http.get(url, params=None if signed else params)
            if response.status_code in (403, 412, 429):
                raise BiliError("B 站限制了当前会话或网络访问，请稍后检测账号", state="blocked")
            response.raise_for_status()
            payload = response.json()
            code = payload.get("code")
            if code == -101 and guest_nav:
                return payload.get("data") or {}
            if code in (-101, -111):
                raise BiliError("B 站登录已失效，请重新扫码", state="needs_login")
            if code in (-352, -412, -509, -403, -401, -351):
                raise BiliError(f"B 站限制了本次请求（{code}），请在官方网页完成验证后重新检测账号", state="blocked")
            if code in (12002, 12061):
                raise BiliError("该视频评论区已关闭或不可见", state="comments_unavailable")
            if code != 0:
                raise BiliError(f"B 站接口返回错误（{code}）", retryable=code in (-500, -503, -504))
            data = payload.get("data")
            if not isinstance(data, dict):
                raise BiliError("B 站接口返回数据结构异常", retryable=True)
            return data
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            raise BiliError("B 站请求失败或返回非预期数据，请检查网络后重试", retryable=True) from None

    async def check(self):
        data = await self.request("/x/web-interface/nav")
        if not data.get("isLogin") or not data.get("mid"):
            raise BiliError("请先扫码登录 B 站", state="needs_login")
        return {"user_id": str(data["mid"]), "nickname": str(data.get("uname") or "")}

    async def qr(self):
        return await self.request("/x/passport-login/web/qrcode/generate", passport=True)

    async def poll(self, key):
        return await self.request("/x/passport-login/web/qrcode/poll", {"qrcode_key": key}, passport=True)

    async def resolve(self, url):
        for _ in range(5):
            url = platform_url(url)
            if urlsplit(url).hostname != "b23.tv":
                return target(url, "url")
            await self.pace()
            try:
                # Scoped jar never attaches Bilibili login cookies to b23.tv.
                response = await self.http.get(url)
            except httpx.HTTPError:
                raise BiliError("B 站短链接解析失败", retryable=True) from None
            if response.status_code not in (301, 302, 303, 307, 308) or not response.headers.get("location"):
                raise BiliError("B 站短链接未返回有效视频地址")
            url = urljoin(url, response.headers["location"])
        raise BiliError("B 站短链接重定向次数过多")

    async def discover(self, kind, value, page):
        if kind == "keyword":
            data = await self.request("/x/web-interface/wbi/search/type", {"search_type": "video", "keyword": value, "page": page, "page_size": 20}, signed=True)
            rows = data.get("result") or []
            last = page >= int(data.get("numPages") or 1)
        else:
            data = await self.request("/x/space/wbi/arc/search", {"mid": value, "pn": page, "ps": 20, "order": "pubdate", "platform": "web", "web_location": "1550101"}, signed=True)
            rows = (data.get("list") or {}).get("vlist") or []
            last = page * 20 >= int((data.get("page") or {}).get("count") or 0)
        return {"ids": [str(r["bvid"]) for r in rows if r.get("bvid")], "end": last or not rows}

    async def detail(self, url):
        url = await self.resolve(url)
        params, part = video_ref(url)
        data = await self.request("/x/web-interface/wbi/view", params, signed=True)
        if params.get("bvid") and data.get("bvid") != params["bvid"] or params.get("aid") and str(data.get("aid")) != params["aid"]:
            raise BiliError("返回的视频 ID 与采集目标不一致")
        return {"video": data, "part": part}

    async def comments(self, aid, cursor):
        return await self.request("/x/v2/reply/wbi/main", {"oid": aid, "type": 1, "mode": 3, "pagination_str": json.dumps({"offset": cursor}, separators=(",", ":")), "plat": 1, "web_location": "1315875"}, signed=True)

    async def replies(self, aid, root, page):
        return await self.request("/x/v2/reply/reply", {"oid": aid, "type": 1, "root": root, "pn": page, "ps": 20})

    async def download(self, bvid, cid, temporary, max_bytes=2 * 1024**3):
        data = await self.request("/x/player/wbi/playurl", {"bvid": bvid, "cid": cid, "qn": 80, "fnval": 1, "fnver": 0, "fourk": 0, "platform": "html5", "high_quality": 1}, signed=True)
        streams = data.get("durl") or []
        if data.get("is_preview") or data.get("is_preview") == 1:
            raise BiliError("当前会话仅可取得试看视频")
        if len(streams) != 1:
            raise BiliError("当前返回 DASH 或多段视频，首版仅保存单文件 MP4")
        url = media_url(streams[0].get("url") or "")
        temporary = Path(temporary)
        temporary.parent.mkdir(parents=True, exist_ok=True)
        digest, size, head = hashlib.sha256(), 0, b""
        try:
            # Media requests deliberately carry no account cookies.
            async with httpx.AsyncClient(timeout=60, trust_env=False, follow_redirects=False, transport=self.media_transport, headers={"Referer": f"https://www.bilibili.com/video/{bvid}", "User-Agent": self.http.headers["User-Agent"]}) as media:
                for _ in range(5):
                    await self.pace()
                    async with media.stream("GET", url) as response:
                        if response.is_redirect:
                            url = media_url(urljoin(url, response.headers.get("location", "")))
                            continue
                        response.raise_for_status()
                        if int(response.headers.get("content-length") or 0) > max_bytes:
                            raise BiliError("视频文件超过当前保存上限")
                        with temporary.open("wb") as handle:
                            async for block in response.aiter_bytes():
                                size += len(block)
                                if size > max_bytes:
                                    raise BiliError("视频文件超过当前保存上限")
                                head = (head + block)[:64]
                                digest.update(block)
                                handle.write(block)
                        if size < 12 or head[4:8] != b"ftyp":
                            raise BiliError("返回文件未通过 MP4 格式检查")
                        return {"state": "saved", "path": str(temporary.resolve()), "sha256": digest.hexdigest(), "size": size, "cid": cid, "quality": data.get("quality")}
                raise BiliError("媒体地址重定向次数过多")
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
