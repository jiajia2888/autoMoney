from __future__ import annotations

import hashlib
import json
import math
import re
import time
from urllib.parse import urlsplit

SITE = "https://www.xiaohongshu.com"
HOSTS = {"www.xiaohongshu.com", "xiaohongshu.com", "xhslink.com", "www.xhslink.com"}


class XhsError(Exception):
    def __init__(self, message, state="", retryable=False):
        super().__init__(message)
        self.state, self.retryable = state, retryable


def target_url(value, kind="url"):
    found = re.search(r"https?://[^\s<>\"'，。]+", value.strip())
    if not found:
        raise ValueError("请粘贴小红书笔记分享链接或博主主页链接")
    url = found.group(0)
    p = urlsplit(url)
    if p.hostname not in HOSTS or p.username or p.password or p.port or p.fragment:
        raise ValueError("只支持小红书官方链接和 xhslink.com 短链接")
    if p.hostname.endswith("xiaohongshu.com"):
        pattern = r"/user/profile/[a-fA-F0-9]{24}" if kind == "creator" else r"/(?:explore|discovery/item)/[a-fA-F0-9]{24}"
        if not re.fullmatch(pattern + "/?", p.path):
            raise ValueError("链接类型不匹配，请使用笔记详情或博主主页链接")
    elif not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+/?", p.path):
        raise ValueError("小红书短链接无效")
    return "https://" + p.netloc + p.path + ("?" + p.query if p.query else "")


def storage_state(value):
    """Accept a Cookie header, browser cookie JSON or Playwright storage state."""
    if isinstance(value, str):
        if len(value) > 200000:
            raise ValueError("Cookie 内容过长")
        value = value.strip()
        if value[:1] in ("[", "{"):
            try:
                value = json.loads(value)
            except ValueError as exc:
                raise ValueError("Cookie JSON 格式无效") from exc
        else:
            value = [{"name": p.split("=", 1)[0].strip(), "value": p.split("=", 1)[1].strip()} for p in value.removeprefix("Cookie:").strip().split(";") if "=" in p]
    cookies = value.get("cookies", []) if isinstance(value, dict) else value
    if not isinstance(cookies, list) or not cookies or len(cookies) > 300:
        raise ValueError("未找到有效 Cookie 列表")
    cleaned = []
    for c in cookies:
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not isinstance(c.get("value"), str):
            raise ValueError("Cookie 条目需要 name 和 value 字符串")
        domain = c.get("domain") or ".xiaohongshu.com"
        if not isinstance(domain, str) or not c["name"] or any(ch.isspace() for ch in c["name"]):
            raise ValueError("Cookie 名称或域名无效")
        if domain.lstrip(".") not in {"xiaohongshu.com", "www.xiaohongshu.com", "edith.xiaohongshu.com"}:
            continue
        expiry = c.get("expires", c.get("expirationDate", -1))
        expiry = float(-1 if expiry is None else expiry)
        if not math.isfinite(expiry) or expiry < -1:
            raise ValueError("Cookie 过期时间无效")
        if not isinstance(c.get("path", "/"), str):
            raise ValueError("Cookie 路径无效")
        cleaned.append({"name": c["name"], "value": c["value"], "domain": domain,
                        "path": c.get("path") or "/", "httpOnly": bool(c.get("httpOnly", False)),
                        "secure": bool(c.get("secure", True)), "sameSite": c.get("sameSite") if c.get("sameSite") in ("Strict", "Lax", "None") else "Lax",
                        "expires": expiry})
    if not any(c["name"] == "web_session" and c["value"] for c in cleaned):
        raise ValueError("Cookie 缺少 web_session；请先在小红书网页完成登录")
    origins = []
    input_origins = value.get("origins", []) if isinstance(value, dict) else []
    if not isinstance(input_origins, list):
        raise ValueError("浏览器存储 origins 应为列表")
    for origin in input_origins:
        if isinstance(origin, dict) and origin.get("origin") == SITE:
            if not isinstance(origin.get("localStorage", []), list):
                raise ValueError("localStorage 应为列表")
            origins.append({"origin": SITE, "localStorage": [{"name": str(i["name"]), "value": str(i["value"])} for i in origin.get("localStorage", []) if isinstance(i, dict) and "name" in i and "value" in i]})
    return {"cookies": cleaned, "origins": origins}


def session_key(state):
    session = next((c["value"] for c in state["cookies"] if c["name"] == "web_session"), "")
    return hashlib.sha256(session.encode()).hexdigest() if session else None


def metric(value):
    # Abbreviated display counts (e.g. 1.2万) are not exact counts.
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    text = str(value).strip().replace(",", "")
    return int(text) if re.fullmatch(r"\d+", text) else None


def get(obj, camel, snake=None, default=""):
    return obj.get(camel, obj.get(snake or camel, default))


def image_urls(items):
    result = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        url = get(item, "urlDefault", "url_default") or get(item, "urlPre", "url_pre") or item.get("url")
        if not url:
            infos = get(item, "infoList", "info_list", [])
            url = next((i.get("url") for i in infos if isinstance(i, dict) and i.get("url")), "")
        if url:
            result.append(str(url))
    return result


def normalize_note(raw):
    identity = str(get(raw, "noteId", "note_id") or raw.get("id") or "")
    if not re.fullmatch(r"[a-fA-F0-9]{24}", identity):
        raise XhsError("笔记缺少有效 ID，页面结构可能已变化")
    user = raw.get("user") or {}
    info = get(raw, "interactInfo", "interact_info", {}) or {}
    images = image_urls(get(raw, "imageList", "image_list", []))
    cover = image_urls([raw.get("cover") or {}])
    return dict(id=identity, type=str(raw.get("type") or "unknown"), title=str(raw.get("title") or get(raw, "displayTitle", "display_title")),
                description=str(raw.get("desc") or ""), author_id=str(get(user, "userId", "user_id")), author=str(user.get("nickname") or user.get("nickName") or ""),
                published_at=str(raw.get("time") or ""), likes=metric(get(info, "likedCount", "liked_count", None)),
                comment_count=metric(get(info, "commentCount", "comment_count", None)), collected_count=metric(get(info, "collectedCount", "collected_count", None)),
                images=images, cover=(cover or images or [""])[0], source_url=f"{SITE}/explore/{identity}", collected_at=time.time())


def normalize_comments(items, limit, replies):
    values, seen = [], set()
    def add(raw, root=""):
        identity = str(raw.get("id") or "")
        if not identity or identity in seen or len(values) >= limit:
            return
        seen.add(identity)
        user = get(raw, "userInfo", "user_info", {}) or {}
        target = get(raw, "targetComment", "target_comment", {}) or {}
        values.append(dict(id=identity, root_id=root, parent_id=str(target.get("id") or root), nickname=str(user.get("nickname") or user.get("nickName") or ""),
                           content=str(raw.get("content") or ""), likes=metric(get(raw, "likeCount", "like_count", None)),
                           published_at=str(get(raw, "createTime", "create_time")), images=image_urls(raw.get("pictures")), collected_at=time.time()))
        if replies:
            for child in get(raw, "subComments", "sub_comments", []) or []:
                add(child, root or identity)
    for raw in items:
        if isinstance(raw, dict):
            add(raw)
    return values


def video_url(note):
    streams = ((note.get("video") or {}).get("media") or {}).get("stream") or {}
    for codec in ("h264", "h265", "av1"):
        for stream in streams.get(codec) or []:
            if stream.get("masterUrl") or stream.get("master_url"):
                return stream.get("masterUrl") or stream["master_url"]
    return ""
