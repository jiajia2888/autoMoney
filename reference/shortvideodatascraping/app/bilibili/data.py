from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit


class BiliError(Exception):
    def __init__(self, message, *, state=None, retryable=False):
        super().__init__(message)
        self.state, self.retryable = state, retryable


BV = re.compile(r"BV[1-9A-HJ-NP-Za-km-z]{10}")
HOSTS = {"www.bilibili.com", "bilibili.com", "m.bilibili.com", "space.bilibili.com", "b23.tv"}


def cookies(value):
    """Accept Cookie headers or browser JSON; return only bilibili-scoped values."""
    if isinstance(value, str):
        text = value.strip()
        if text.startswith(("{", "[")):
            value = json.loads(text)
        else:
            value = dict(part.strip().split("=", 1) for part in text.split(";") if "=" in part)
    if isinstance(value, dict) and "cookies" in value:
        value = value["cookies"]
    if isinstance(value, list):
        result = {}
        for item in value:
            if not isinstance(item, dict):
                raise ValueError("Cookie 格式无效")
            domain = item.get("domain", ".bilibili.com")
            if not isinstance(domain, str) or domain.lstrip(".") not in {"bilibili.com", "www.bilibili.com", "passport.bilibili.com", "api.bilibili.com"}:
                raise ValueError("Cookie 域名无效")
            result[item.get("name")] = item.get("value")
        value = result
    if not isinstance(value, dict) or not value.get("SESSDATA"):
        raise ValueError("Cookie 缺少 SESSDATA")
    for key, item in value.items():
        if not isinstance(key, str) or not re.fullmatch(r"[\w-]{1,100}", key) or not isinstance(item, str) or not item or any(ord(c) < 32 or ord(c) > 126 or c in ";\r\n" for c in item):
            raise ValueError("Cookie 格式无效")
    return value


def session_key(state):
    return hashlib.sha256(state["SESSDATA"].encode()).hexdigest()


def platform_url(value):
    found = re.search(r"https?://[^\s<>\"'，。]+", value)
    if not found:
        raise ValueError("请输入 B 站视频、UP 主主页或 b23.tv 分享链接")
    parsed = urlsplit(found.group(0).rstrip(")）"))
    if parsed.scheme not in ("https", "http") or parsed.hostname not in HOSTS or parsed.username or parsed.password or parsed.port:
        raise ValueError("仅支持 B 站官方链接")
    return parsed._replace(scheme="https", fragment="").geturl()


def target(value, kind):
    value = value.strip()
    if kind == "keyword":
        if not value or len(value) > 100:
            raise ValueError("关键词长度应为 1–100 字")
        return value
    if kind == "creator":
        if re.fullmatch(r"[1-9]\d{0,19}", value):
            return value
        parsed = urlsplit(platform_url(value))
        if parsed.hostname != "space.bilibili.com" or not re.fullmatch(r"/[1-9]\d{0,19}/?(?:upload/video)?/?", parsed.path):
            raise ValueError("请输入 UP 主 UID 或 space.bilibili.com 主页链接")
        return parsed.path.strip("/").split("/")[0]
    if BV.fullmatch(value) or re.fullmatch(r"av[1-9]\d{0,19}", value, re.I):
        return "https://www.bilibili.com/video/" + value
    url = platform_url(value)
    parsed = urlsplit(url)
    if parsed.hostname == "b23.tv" and re.fullmatch(r"/[A-Za-z0-9]+/?", parsed.path):
        return url
    if parsed.hostname not in {"www.bilibili.com", "bilibili.com", "m.bilibili.com"} or not re.fullmatch(r"/video/(?:BV[1-9A-HJ-NP-Za-km-z]{10}|av[1-9]\d{0,19})/?", parsed.path, re.I):
        raise ValueError("视频链接格式无效")
    part = parse_qs(parsed.query).get("p", ["1"])[0]
    if not part.isdigit() or not 1 <= int(part) <= 10000:
        raise ValueError("分 P 编号无效")
    return f"https://www.bilibili.com{parsed.path.rstrip('/')}" + (f"?p={int(part)}" if int(part) != 1 else "")


def video_ref(url):
    parsed = urlsplit(url)
    identity = parsed.path.strip("/").split("/")[-1]
    return ({"bvid": identity} if identity.startswith("BV") else {"aid": identity[2:]}), int(parse_qs(parsed.query).get("p", ["1"])[0])


def metric(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def timestamp(value):
    try:
        return datetime.fromtimestamp(int(value), timezone.utc).isoformat() if value else ""
    except (ValueError, TypeError, OverflowError, OSError):
        return ""


def image_url(value):
    if not isinstance(value, str):
        return ""
    value = "https:" + value if value.startswith("//") else value
    return value if urlsplit(value).scheme == "https" else ""


def normalize_video(raw):
    identity, aid = str(raw.get("bvid") or ""), str(raw.get("aid") or "")
    if not BV.fullmatch(identity) or not aid.isdigit():
        raise BiliError("视频详情缺少有效 BV/AV 标识，停止保存")
    owner, stat = raw.get("owner") or {}, raw.get("stat") or {}
    return dict(id=identity, aid=aid, title=str(raw.get("title") or ""), description=str(raw.get("desc") or ""),
                author_id=str(owner.get("mid") or ""), author=str(owner.get("name") or ""), published_at=timestamp(raw.get("pubdate")),
                duration=metric(raw.get("duration")), views=metric(stat.get("view")), likes=metric(stat.get("like")),
                coins=metric(stat.get("coin")), favorites=metric(stat.get("favorite")), shares=metric(stat.get("share")),
                danmaku_count=metric(stat.get("danmaku")), comment_count=metric(stat.get("reply")), cover=image_url(raw.get("pic")),
                source_url="https://www.bilibili.com/video/" + identity,
                parts=[{"cid": str(p.get("cid") or ""), "page": p.get("page"), "title": str(p.get("part") or ""), "duration": metric(p.get("duration"))} for p in raw.get("pages") or []],
                collected_at=time.time())


def normalize_comment(raw, root=""):
    identity = str(raw.get("rpid_str") or raw.get("rpid") or "")
    if not identity.isdigit() or identity == "0":
        raise BiliError("评论缺少有效 ID，停止保存")
    member, content = raw.get("member") or {}, raw.get("content") or {}
    parent = str(raw.get("parent_str") or raw.get("parent") or "")
    return dict(id=identity, root_id=root, parent_id=(parent if parent != "0" else "") or root,
                user_id=str(member.get("mid") or ""), nickname=str(member.get("uname") or ""), content=str(content.get("message") or ""),
                published_at=timestamp(raw.get("ctime")), likes=metric(raw.get("like")),
                images=[url for p in content.get("pictures") or [] if (url := image_url(p.get("img_src")))], collected_at=time.time())
