from __future__ import annotations

import hashlib
import json
import math
import re
import time
from urllib.parse import parse_qs, urlsplit

SITE = "https://www.douyin.com"
HOSTS = {"www.douyin.com", "douyin.com", "v.douyin.com", "www.iesdouyin.com", "iesdouyin.com"}


class DouyinError(Exception):
    def __init__(self, message, state="", retryable=False):
        super().__init__(message)
        self.state, self.retryable = state, retryable


def target_url(value, kind="url"):
    value = value.strip()
    if kind == "url" and re.fullmatch(r"\d{15,25}", value):
        return SITE + "/video/" + value
    found = re.search(r"https?://[^\s<>\"'，。]+", value)
    if not found:
        raise ValueError("请粘贴抖音作品链接、作品 ID 或博主主页链接")
    p = urlsplit(found.group(0).rstrip(".,;；)）"))
    if p.hostname not in HOSTS or p.username or p.password or p.port or p.fragment:
        raise ValueError("只支持抖音官方作品、主页及 v.douyin.com 短链接")
    if p.hostname == "v.douyin.com":
        if not re.fullmatch(r"/[A-Za-z0-9_-]+/?", p.path):
            raise ValueError("抖音短链接无效")
        return "https://v.douyin.com" + p.path
    if kind == "creator":
        if not re.fullmatch(r"/user/[A-Za-z0-9_-]{5,200}/?", p.path):
            raise ValueError("请使用抖音博主主页 /user/ 链接")
        return SITE + p.path.rstrip("/")
    match = re.fullmatch(r"/(?:video|note|share/video|share/note)/(\d{15,25})/?", p.path)
    identity = match.group(1) if match else (parse_qs(p.query).get("modal_id") or [""])[0]
    if not re.fullmatch(r"\d{15,25}", identity):
        raise ValueError("请使用包含作品 ID 的抖音详情链接")
    return SITE + ("/note/" if "/note/" in p.path else "/video/") + identity


def video_id(url):
    match = re.search(r"/(?:video|note)/(\d{15,25})", urlsplit(url).path)
    return match.group(1) if match else (parse_qs(urlsplit(url).query).get("modal_id") or [""])[0]


def storage_state(value):
    if isinstance(value, str):
        if len(value) > 200000:
            raise ValueError("Cookie 内容过长")
        value = value.strip()
        if value[:1] in ("[", "{"):
            try:
                value = json.loads(value)
            except ValueError as exc:
                raise ValueError("Cookie JSON 无效") from exc
        else:
            value = [{"name": i.split("=", 1)[0].strip(), "value": i.split("=", 1)[1].strip()}
                     for i in value.removeprefix("Cookie:").strip().split(";") if "=" in i]
    cookies = value.get("cookies", []) if isinstance(value, dict) else value
    if not isinstance(cookies, list) or not cookies or len(cookies) > 500:
        raise ValueError("未找到有效 Cookie 列表")
    cleaned = []
    for c in cookies:
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not isinstance(c.get("value"), str):
            raise ValueError("Cookie 条目需要 name 和 value 字符串")
        domain = c.get("domain") or ".douyin.com"
        if not isinstance(domain, str) or domain.lstrip(".") not in {"douyin.com", "www.douyin.com", "sso.douyin.com"}:
            continue
        # Chrome exposes anonymous cookies written by the site's own scripts.
        # They carry no authentication identity and must not reject the session.
        if not c["name"]:
            continue
        if any(i.isspace() or i in ";\r\n" for i in c["name"]):
            raise ValueError("Cookie 名称无效")
        expiry = c.get("expires", c.get("expirationDate", -1))
        expiry = float(-1 if expiry is None else expiry)
        if not math.isfinite(expiry) or expiry < -1:
            raise ValueError("Cookie 过期时间无效")
        path = c.get("path") or "/"
        if not isinstance(path, str) or not path.startswith("/"):
            raise ValueError("Cookie 路径无效")
        cleaned.append({"name": c["name"], "value": c["value"], "domain": domain, "path": path,
                        "httpOnly": bool(c.get("httpOnly", False)), "secure": bool(c.get("secure", True)),
                        "sameSite": c.get("sameSite") if c.get("sameSite") in ("Lax", "Strict", "None") else "Lax", "expires": expiry})
    if not any(c["name"] in ("sessionid", "sessionid_ss") and c["value"] for c in cleaned):
        raise ValueError("缺少 sessionid/sessionid_ss，请先登录抖音网页版")
    origins = value.get("origins", []) if isinstance(value, dict) else []
    if not isinstance(origins, list):
        raise ValueError("origins 应为列表")
    safe_origins = []
    for item in origins:
        if not isinstance(item, dict) or item.get("origin") not in {SITE, "https://douyin.com"}:
            continue
        local = item.get("localStorage", [])
        if not isinstance(local, list):
            raise ValueError("localStorage 应为列表")
        safe_origins.append({"origin": item["origin"], "localStorage": [{"name": i["name"], "value": i["value"]}
                            for i in local if isinstance(i, dict) and isinstance(i.get("name"), str) and isinstance(i.get("value"), str)]})
    return {"cookies": cleaned, "origins": safe_origins}


def session_key(state):
    cookies = {c["name"]: c["value"] for c in state["cookies"]}
    value = cookies.get("sessionid") or cookies.get("sessionid_ss")
    return hashlib.sha256(value.encode()).hexdigest() if value else None


def metric(value):
    if isinstance(value, bool):
        return None
    s = str(value).strip().replace(",", "")
    return int(s) if re.fullmatch(r"\d+", s) else None


def urls(value):
    if not isinstance(value, dict):
        return []
    return [u for u in value.get("url_list", value.get("urlList", [])) if isinstance(u, str) and u.startswith("https://")]


def normalize_video(raw):
    identity = str(raw.get("aweme_id") or raw.get("awemeId") or "")
    if not re.fullmatch(r"\d{15,25}", identity):
        raise DouyinError("作品缺少有效 ID，抖音页面结构可能已变化")
    author, stats, video = raw.get("author") or {}, raw.get("statistics") or {}, raw.get("video") or {}
    images = []
    for item in raw.get("images") or []:
        images.extend(urls(item)[:1])
    cover = urls(video.get("cover")) or urls(video.get("origin_cover")) or images
    description = str(raw.get("desc") or "")
    return dict(id=identity, type="image" if images else "video", title=str(raw.get("preview_title") or description[:100]),
                description=description, author_id=str(author.get("sec_uid") or author.get("uid") or ""),
                author=str(author.get("nickname") or ""), published_at=str(raw.get("create_time") or ""),
                likes=metric(stats.get("digg_count")), comment_count=metric(stats.get("comment_count")),
                collected_count=metric(stats.get("collect_count")), share_count=metric(stats.get("share_count")),
                duration=metric(video.get("duration")), cover=(cover or [""])[0], images=images,
                source_url=f"{SITE}/{'note' if images else 'video'}/{identity}", collected_at=time.time())


def normalize_comments(items, limit, replies):
    result, seen = [], set()
    def add(raw, root=""):
        identity = str(raw.get("cid") or "")
        if not re.fullmatch(r"\d{5,30}", identity) or identity in seen or len(result) >= limit:
            return
        parent = str(raw.get("reply_id") or "")
        parent = "" if parent == "0" else parent
        # The reply endpoint's item.reply_id points at the root comment;
        # reply_to_reply_id identifies the direct parent of a nested reply.
        root = root or parent
        if root and not replies:
            return
        seen.add(identity)
        pictures = []
        for image in raw.get("image_list") or []:
            pictures.extend(urls(image.get("origin_url") or image)[:1])
        reply_to = str(raw.get("reply_to_reply_id") or "")
        result.append(dict(id=identity, root_id=root, parent_id=reply_to if reply_to not in ("", "0") else parent or root,
                           nickname=str((raw.get("user") or {}).get("nickname") or ""), content=str(raw.get("text") or ""),
                           published_at=str(raw.get("create_time") or ""), likes=metric(raw.get("digg_count")), images=pictures, collected_at=time.time()))
        if replies:
            for child in raw.get("reply_comment") or []:
                add(child, identity)
    for item in items:
        if isinstance(item, dict):
            add(item)
    return result


def media_url(raw):
    video = raw.get("video") or {}
    candidates = urls(video.get("play_addr")) or urls(video.get("download_addr"))
    return candidates[0] if candidates else ""
