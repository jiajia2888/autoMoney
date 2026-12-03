from __future__ import annotations

import hashlib
import json
import math
import re
import time
from urllib.parse import parse_qs, urlsplit, urlunsplit

SITE = "https://www.kuaishou.com"
HOSTS = {"www.kuaishou.com", "kuaishou.com", "v.kuaishou.com", "m.kuaishou.com", "c.kuaishou.com"}
SESSION_COOKIES = ("passToken", "kuaishou.server.web_st")
ID = r"[A-Za-z0-9_-]{1,100}"


class KuaishouError(Exception):
    def __init__(self, message, state="", retryable=False):
        super().__init__(message)
        self.state, self.retryable = state, retryable


def target_url(value, kind="url"):
    match = re.search(r"https?://[^\s<>\"'，。]+", value.strip())
    if not match:
        raise ValueError("请粘贴快手作品分享链接或博主主页链接")
    p = urlsplit(match.group(0))
    if p.hostname not in HOSTS or p.username or p.password or p.port or p.fragment:
        raise ValueError("只支持快手官方作品、主页及 v.kuaishou.com 短链接")
    if p.hostname == "v.kuaishou.com":
        valid = re.fullmatch(r"/(?:f/)?" + ID + r"/?", p.path)
    elif kind == "creator":
        valid = re.fullmatch(r"/profile/" + ID + r"/?", p.path)
    else:
        valid = re.fullmatch(r"/(?:short-video|photo)/" + ID + r"/?", p.path)
        valid = valid or (p.path in ("/fw/photo", "/fw/photo/") and re.fullmatch(ID, parse_qs(p.query).get("photoId", [""])[0]))
    if not valid:
        raise ValueError("链接类型不匹配，请使用快手作品或博主主页链接")
    return urlunsplit(("https", p.hostname, p.path, p.query, ""))


def video_id(url):
    p = urlsplit(url)
    match = re.fullmatch(r"/(?:short-video|photo)/(" + ID + r")/?", p.path)
    return match.group(1) if match else parse_qs(p.query).get("photoId", [""])[0] if p.path.rstrip("/") == "/fw/photo" else ""


def storage_state(value):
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
            value = [{"name": part.split("=", 1)[0].strip(), "value": part.split("=", 1)[1].strip()}
                     for part in value.removeprefix("Cookie:").strip().split(";") if "=" in part]
    cookies = value.get("cookies", []) if isinstance(value, dict) else value
    if not isinstance(cookies, list) or not cookies or len(cookies) > 300:
        raise ValueError("未找到有效 Cookie 列表")
    cleaned = []
    for cookie in cookies:
        if not isinstance(cookie, dict) or not isinstance(cookie.get("name"), str) or not isinstance(cookie.get("value"), str):
            raise ValueError("Cookie 条目需要 name 和 value 字符串")
        domain = cookie.get("domain") or ".kuaishou.com"
        if not isinstance(domain, str) or not cookie["name"] or any(c.isspace() for c in cookie["name"]):
            raise ValueError("Cookie 名称或域名无效")
        if domain.lstrip(".") not in HOSTS:
            continue
        expiry = cookie.get("expires", cookie.get("expirationDate", -1))
        expiry = float(-1 if expiry is None else expiry)
        if not math.isfinite(expiry) or expiry < -1 or not isinstance(cookie.get("path", "/"), str):
            raise ValueError("Cookie 路径或过期时间无效")
        cleaned.append({"name": cookie["name"], "value": cookie["value"], "domain": domain, "path": cookie.get("path") or "/",
                        "expires": expiry, "httpOnly": bool(cookie.get("httpOnly", False)), "secure": bool(cookie.get("secure", True)),
                        "sameSite": cookie.get("sameSite") if cookie.get("sameSite") in ("Strict", "Lax", "None") else "Lax"})
    if not any(c["name"] in SESSION_COOKIES and c["value"] and (c["expires"] == -1 or c["expires"] > time.time()) for c in cleaned):
        raise ValueError("请导入已登录快手网页的 Cookie（passToken 或 kuaishou.server.web_st）")
    origins = []
    inputs = value.get("origins", []) if isinstance(value, dict) else []
    if not isinstance(inputs, list):
        raise ValueError("浏览器存储 origins 应为列表")
    for origin in inputs:
        if isinstance(origin, dict) and origin.get("origin") == SITE:
            if not isinstance(origin.get("localStorage", []), list):
                raise ValueError("localStorage 应为列表")
            origins.append({"origin": SITE, "localStorage": [{"name": str(i["name"]), "value": str(i["value"])} for i in origin.get("localStorage", []) if isinstance(i, dict) and "name" in i and "value" in i]})
    return {"cookies": cleaned, "origins": origins}


def session_key(state):
    # Prefer a stable account login token over rotating service tokens.
    for name in SESSION_COOKIES:
        values = sorted({c["value"] for c in state["cookies"] if c["name"] == name and c["value"]})
        if values:
            return hashlib.sha256((name + "\0" + "\0".join(values)).encode()).hexdigest()


def metric(value):
    if isinstance(value, bool):
        return None
    text = str(value).strip().replace(",", "")
    return int(text) if re.fullmatch(r"\d+", text) else None


def normalize_video(raw):
    photo, author = raw.get("photo") or {}, raw.get("author") or {}
    identity = str(photo.get("id") or photo.get("photoId") or "")
    if not re.fullmatch(ID, identity):
        raise KuaishouError("作品缺少有效 ID，快手页面结构可能已变化")
    caption = str(photo.get("caption") or photo.get("originCaption") or "")
    return dict(id=identity, type="video", title=caption[:200], description=caption,
                author_id=str(author.get("id") or ""), author=str(author.get("name") or ""),
                published_at=str(photo.get("timestamp") or ""), likes=metric(photo.get("realLikeCount", photo.get("likeCount"))),
                comment_count=metric(photo.get("commentCount")), collected_count=None, view_count=metric(photo.get("viewCount")),
                cover=str(photo.get("coverUrl") or ""), images=[], source_url=f"{SITE}/short-video/{identity}", collected_at=time.time())


def normalize_comments(items, limit, replies):
    result, seen = [], set()
    def add(raw, root=""):
        identity = str(raw.get("comment_id") or raw.get("commentId") or raw.get("id") or "")
        if not identity or identity in seen or len(result) >= limit or (root and not replies):
            return
        seen.add(identity)
        user = raw.get("author") or {}
        root = str(raw.get("rootCommentId") or raw.get("root_comment_id") or root)
        parent = str(raw.get("replyToCommentId") or raw.get("reply_to_comment_id") or root)
        result.append(dict(id=identity, root_id=root, parent_id=parent,
                           nickname=str(raw.get("author_name") or raw.get("authorName") or user.get("name") or ""),
                           content=str(raw.get("content") or ""), published_at=str(raw.get("timestamp") or ""),
                           likes=metric(raw.get("likeCount", raw.get("like_count"))), images=[], collected_at=time.time()))
        if replies:
            for child in raw.get("subComments") or raw.get("subCommentsV2") or []:
                if isinstance(child, dict):
                    add(child, root or identity)
    for item in items:
        if isinstance(item, dict):
            add(item)
    return result


def media_url(raw):
    photo = raw.get("photo") or {}
    return str(photo.get("photoUrl") or "")
