"""Local adapter for Xiaohongshu (XHS) creator notes and videos collection.

Uses a separate persistent browser profile or isolated cookies;
never reads default system browser cookies.
stdout emits a single JSON document. Supports both image-text and video notes.
"""
from __future__ import annotations
import argparse
import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import signal
import sys
from datetime import datetime, timezone
import random
import sqlite3
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
ID_RE = re.compile(r"[a-fA-F0-9]{24}")
STAGE = "初始化采集环境"
LOGIN_PROBE_TIMEOUT = 5
TRANSIENT_COOKIE_NAMES = frozenset({"sec_poison_id", "websectiga", "acw_tc", "loadts", "abRequestId", "unread"})
NETWORK_ERROR_RE = re.compile(r"net::(ERR_[A-Z_]+)|Timeout \d+ms exceeded")
NETWORK_REASONS = {
    "ERR_TUNNEL_CONNECTION_FAILED": "本机代理隧道未连通，系统代理对小红书的 CONNECT 失败",
    "ERR_PROXY_CONNECTION_FAILED": "本机代理端口无响应",
    "ERR_NAME_NOT_RESOLVED": "域名解析失败",
    "ERR_INTERNET_DISCONNECTED": "本机网络已断开",
    "ERR_CONNECTION_RESET": "连接被重置",
    "ERR_CONNECTION_CLOSED": "连接被关闭",
    "ERR_CONNECTION_TIMED_OUT": "连接超时",
    "ERR_TIMED_OUT": "连接超时",
    "ERR_NETWORK_CHANGED": "网络切换",
}
GOTO_RETRY_DELAYS = (5, 15)
STEALTH_INIT_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
"""

STATE_SCRIPT = """() => {
  const s = window.__INITIAL_STATE__;
  if (!s) return null;
  const unref = v => (v && (v.value !== undefined ? v.value : v._value !== undefined ? v._value : v));
  const user = unref(s.user?.userInfo);
  const notes = unref(s.user?.notes);
  const tab = unref(s.user?.activeTab)?.index || 0;
  const list = Array.isArray(notes?.[tab]) ? notes[tab] : (Array.isArray(notes) ? notes : []);
  const searchFeeds = unref(s.search?.feeds) || [];
  const searchUsers = unref(s.search?.users) || [];
  const noteDetailMap = unref(s.note?.noteDetailMap) || {};
  return { user, list, hasMore: unref(s.user?.hasMore), searchFeeds, searchUsers, noteDetailMap };
}"""


class NetworkError(ValueError):
    """Connection-level failure: the request never reached XHS, so login state is unknown and still assumed valid."""


def network_error_code(text: str) -> str | None:
    m = NETWORK_ERROR_RE.search(text or "")
    if not m:
        return None
    return m.group(1) or "TIMEOUT"


def network_error_message(code: str, attempts: int) -> str:
    reason = NETWORK_REASONS.get(code, "页面加载超时" if code == "TIMEOUT" else "网络连接异常")
    label = "页面加载超时" if code == "TIMEOUT" else f"net::{code}"
    return (
        f"网络连接失败（{label}：{reason}），已连续尝试 {attempts} 次；请求未到达小红书，"
        "这不是账号失效，无需扫码，稍后自动重试；若持续出现请检查本机代理/VPN"
    )


async def goto_with_retry(page, url: str, delays=GOTO_RETRY_DELAYS, timeout: int = 30000):
    """Retry only connection-level failures; anything that reached XHS is returned for normal guard checks."""
    attempts = len(delays) + 1
    for i in range(attempts):
        try:
            return await page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        except Exception as exc:  # Playwright raises its own Error/TimeoutError types
            code = network_error_code(str(exc))
            if not code:
                raise
            if i == attempts - 1:
                raise NetworkError(network_error_message(code, attempts)) from None
            await asyncio.sleep(delays[i])


def canonical_id(value: str) -> str:
    value = value.strip()
    if ID_RE.fullmatch(value):
        return value
    u = urlparse(value)
    if "xiaohongshu.com" not in u.netloc and "xhslink.com" not in u.netloc:
        raise ValueError("账号主页地址无效，仅支持小红书官方链接或博主ID")
    match = re.search(r"/user/profile/([a-fA-F0-9]{24})", u.path)
    if match:
        return match.group(1)
    # Check if path itself is the 24-char id
    match2 = re.search(r"([a-fA-F0-9]{24})", value)
    if match2:
        return match2.group(1)
    raise ValueError("无法识别小红书博主标识（需包含 24 位创作者 ID）")


def parse_metric(value) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value))
    text = str(value).strip().replace(",", "")
    if re.fullmatch(r"\d+", text):
        return int(text)
    m = re.match(r"^([\d.]+)\s*万\+?$", text)
    if m:
        try:
            return int(float(m.group(1)) * 10000)
        except ValueError:
            return 0
    m2 = re.match(r"^([\d.]+)\s*w\+?$", text, re.IGNORECASE)
    if m2:
        try:
            return int(float(m2.group(1)) * 10000)
        except ValueError:
            return 0
    return 0


def normalize_post(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        raise ValueError("笔记字段结构异常")
    card = raw.get("noteCard") or raw.get("note_card") or raw
    nid = str(card.get("noteId") or card.get("note_id") or card.get("id") or raw.get("id") or raw.get("noteId") or "")
    if not ID_RE.fullmatch(nid):
        return None

    title = str(card.get("displayTitle") or card.get("display_title") or card.get("title") or "")
    if not title:
        desc = str(card.get("desc") or "")
        title = desc.split("\n")[0].strip()[:80] or "小红书笔记"

    def extract_img(obj):
        if not isinstance(obj, dict):
            return ""
        u = obj.get("urlDefault") or obj.get("url_default") or obj.get("urlPre") or obj.get("url_pre") or obj.get("url") or ""
        if not u:
            infos = obj.get("infoList") or obj.get("info_list") or []
            if isinstance(infos, list):
                u = next((i.get("url") for i in infos if isinstance(i, dict) and i.get("url")), "")
        u = str(u).strip()
        if u.startswith("http://") and ".xhscdn.com/" in u:
            u = "https://" + u[len("http://"):]
        return u

    cover = extract_img(card.get("cover") or {})
    if not cover:
        images = card.get("imageList") or card.get("image_list") or []
        if isinstance(images, list) and images:
            cover = extract_img(images[0])

    info = card.get("interactInfo") or card.get("interact_info") or {}
    likes = parse_metric(info.get("likedCount") or info.get("liked_count") or card.get("likes"))
    comments = parse_metric(info.get("commentCount") or info.get("comment_count"))
    collected = parse_metric(info.get("collectedCount") or info.get("collected_count"))
    shares = parse_metric(info.get("shareCount") or info.get("share_count") or info.get("sharedCount") or info.get("shared_count"))

    published = None
    created = card.get("time") or raw.get("time")
    if isinstance(created, (int, float)) and created > 0:
        ts = created / 1000.0 if created > 1e11 else float(created)
        published = datetime.fromtimestamp(ts, timezone.utc).isoformat()

    raw_type = str(card.get("type") or raw.get("type") or "normal").lower()
    note_type = "video" if raw_type == "video" else "normal"
    token = str(raw.get("xsecToken") or raw.get("xsec_token") or card.get("xsecToken") or card.get("xsec_token") or "").strip()
    note_url = f"https://www.xiaohongshu.com/explore/{nid}"
    if token:
        from urllib.parse import urlencode
        note_url = f"{note_url}?{urlencode({'xsec_token': token, 'xsec_source': 'pc_user'})}"

    return dict(
        platform_id=nid,
        url=note_url,
        title=title,
        cover_url=cover,
        nonce=note_type,
        likes=likes,
        comments=comments,
        favorites=collected,
        shares=shares,
        published_at=published,
    )


def load_credentials(path: str | Path | None):
    if not path or not Path(path).exists():
        return None
    try:
        raw = Path(path).read_bytes()
        if len(raw) > 262144:
            raise ValueError()
        data = json.loads(raw)
        cookie_str = data.get("cookie", "")
        ua = data.get("user_agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
        if not isinstance(cookie_str, str):
            raise ValueError()
        cookies_list = []
        clean_parts = []
        for part in cookie_str.split(";"):
            part = part.strip()
            if not part or "=" not in part:
                continue
            name, sep, val = part.partition("=")
            name, val = name.strip(), val.strip()
            if not name:
                continue
            if name in TRANSIENT_COOKIE_NAMES:
                continue
            clean_parts.append(f"{name}={val}")
            cookies_list.append({"name": name, "value": val, "domain": ".xiaohongshu.com", "path": "/"})
        # Structured cookies (saved from the browser) keep the site's own expiry so the
        # persistent profile retains them. They are used only when they match the cookie
        # header exactly, so a manually pasted Cookie always wins over older saved entries.
        structured = {}
        for c in data.get("cookies") or []:
            if not isinstance(c, dict):
                continue
            name, val, domain = str(c.get("name") or ""), str(c.get("value") or ""), str(c.get("domain") or "")
            if not name or not domain.lstrip(".").endswith("xiaohongshu.com"):
                continue
            entry = {"name": name, "value": val, "domain": domain, "path": str(c.get("path") or "/")}
            expires = c.get("expires")
            if isinstance(expires, (int, float)) and expires > 0:
                entry["expires"] = float(expires)
            if isinstance(c.get("httpOnly"), bool):
                entry["httpOnly"] = c["httpOnly"]
            if isinstance(c.get("secure"), bool):
                entry["secure"] = c["secure"]
            if c.get("sameSite") in ("Strict", "Lax", "None"):
                entry["sameSite"] = c["sameSite"]
            structured[name] = entry
        cookies_list = [structured[c["name"]] if structured.get(c["name"], {}).get("value") == c["value"] else c for c in cookies_list]
        return "; ".join(clean_parts) or cookie_str, ua, cookies_list
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("本地小红书 Cookie 配置无效，请重新保存") from None


async def save_credentials_from_context(context, page, credentials_file: str | Path | None, fallback_ua: str = ""):
    if not credentials_file:
        return
    with contextlib.suppress(Exception):
        cookies = await context.cookies("https://www.xiaohongshu.com")
        seen = {}
        structured = {}
        for c in cookies:
            name = (c.get("name") or "").strip()
            val = (c.get("value") or "").strip()
            if not name or not val or name in TRANSIENT_COOKIE_NAMES:
                continue
            seen[name] = val
            structured[name] = {
                k: c[k] for k in ("name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite") if k in c
            }
        if not (seen.get("web_session") or seen.get("a1")):
            return
        cookie_str = "; ".join(f"{k}={v}" for k, v in seen.items())
        ua = fallback_ua
        if not ua and page:
            with contextlib.suppress(Exception):
                ua = await page.evaluate("() => navigator.userAgent")
        ua = (ua or "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36").strip()
        ua = re.sub(r"HeadlessChrome/", "Chrome/", ua)
        payload = {
            "cookie": cookie_str,
            "user_agent": ua,
            "cookies": list(structured.values()),
            "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        p = Path(credentials_file)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False))
        os.chmod(tmp, 0o600)
        tmp.replace(p)


def login_expires_at(cookies) -> str | None:
    """Expiry the site itself set on web_session; None for session cookies or manual Cookie headers."""
    for c in cookies or []:
        if c.get("name") == "web_session" and isinstance(c.get("expires"), (int, float)) and c["expires"] > 0:
            return datetime.fromtimestamp(c["expires"], timezone.utc).isoformat().replace("+00:00", "Z")
    return None


async def logged_in(context, page) -> bool:
    try:
        cur_url = page.url or ""
        if "/website-login/captcha" in cur_url or "/login" in cur_url:
            return False
        state = await page.evaluate(STATE_SCRIPT)
        if isinstance(state, dict):
            user = state.get("user") or {}
            uid = user.get("userId") or user.get("user_id")
            if uid and not user.get("guest"):
                return True
    except Exception:
        pass
    return False


async def check_page_guard(page, require_login: bool = False):
    try:
        cur_url = page.url or ""
        if "/website-login/captcha" in cur_url:
            raise ValueError(
                "小红书触发安全保护验证（Token 未失效）：请点击右上角「小红书已连接」→「打开小红书登录窗口」，用小红书 APP 扫一下安全验证二维码即可恢复，无需重新抓包配 Cookie"
            )
        body = (await page.locator("body").inner_text())[:8000]
        if "300012" in body and "当前网络存在风险" in body:
            raise ValueError("小红书返回 300012：当前网络存在风险，请切换可靠网络后重试")
        if "扫码验证身份" in body or "为保护账号安全" in body:
            raise ValueError(
                "小红书触发安全保护验证（Token 未失效）：请点击右上角「小红书已连接」→「打开小红书登录窗口」，用小红书 APP 扫一下安全验证二维码即可恢复，无需重新抓包配 Cookie"
            )
        if "请求太频繁" in body:
            raise ValueError(
                "小红书提示请求过于频繁（已自动暂停高频重试）：请稍后或点击右上角「打开小红书登录窗口」完成扫码验证后恢复"
            )
        challenge = page.locator("#captcha-div, .fe-captcha-app, .captcha-container, .verify-container, #captcha")
        if (await challenge.count() and await challenge.first.is_visible()) or (
            len(body) < 1200 and any(t in body for t in ("访问频次异常", "网络环境存在风险", "请完成验证", "滑块验证"))
        ):
            raise ValueError("小红书触发滑块或扫码安全验证，请点击右上角连接小红书打开专用窗口完成验证")
        if "/login" in cur_url or (require_login and await page.locator(".login-container").is_visible()):
            raise ValueError("小红书登录已失效或尚未登录，请先连接小红书账号")
    except ValueError:
        raise
    except Exception:
        pass


async def collect_from_browser(page, url: str, max_items: int) -> dict:
    global STAGE
    STAGE = "正在打开博主主页"
    await goto_with_retry(page, url)

    # Wait for hydration or immediate guard redirect
    STAGE = "正在等待页面初始化"
    hydrated = False
    for i in range(24):
        cur_url = page.url or ""
        if "/website-login/captcha" in cur_url or "/login" in cur_url:
            if i >= 2:
                break
        try:
            if await page.evaluate("() => !!window.__INITIAL_STATE__"):
                hydrated = True
                break
        except Exception:
            pass
        await asyncio.sleep(0.5)

    if not hydrated:
        await check_page_guard(page, require_login=True)
        raise ValueError("小红书博主页面未能在限定时间内完成加载")

    await check_page_guard(page, require_login=False)

    STAGE = "正在提取博主笔记列表"
    posts = []
    seen = set()
    stagnant_count = 0

    for scroll_turn in range(15):
        try:
            res = await page.evaluate(STATE_SCRIPT)
        except Exception:
            res = None

        if not isinstance(res, dict):
            await asyncio.sleep(1)
            continue

        items = res.get("list") or []
        new_found = 0
        for raw in items:
            p = normalize_post(raw)
            if p and p["platform_id"] not in seen:
                seen.add(p["platform_id"])
                posts.append(p)
                new_found += 1
                if len(posts) >= max_items:
                    break

        if len(posts) >= max_items:
            return {"posts": posts[:max_items], "complete": True, "stop_reason": "已达到指定扫描数量上限"}

        if not res.get("hasMore", True):
            break

        if new_found == 0:
            stagnant_count += 1
            if stagnant_count >= 2:
                break
        else:
            stagnant_count = 0

        # Gentle human-like scroll to avoid anti-bot rate limits
        scroll_px = random.randint(650, 950)
        await page.evaluate(f"() => window.scrollBy(0, {scroll_px})")
        await asyncio.sleep(random.uniform(1.6, 2.4))

    if not posts:
        await check_page_guard(page, require_login=True)
    return {"posts": posts, "complete": True, "stop_reason": "已完成博主作品扫描"}


def _load_known_enriched_ids() -> set[str]:
    db_path = ROOT / ".local" / "monitor.db"
    if not db_path.exists():
        return set()
    with contextlib.suppress(Exception):
        conn = sqlite3.connect(str(db_path))
        try:
            rows = conn.execute(
                "SELECT platform_id FROM videos WHERE comments > 0 OR favorites > 0 OR shares > 0 OR published_at IS NOT NULL"
            ).fetchall()
            return {str(r[0]) for r in rows if r and r[0]}
        finally:
            conn.close()
    return set()


async def enrich_posts_metrics(posts: list[dict], cookie_str: str, ua: str, max_enrich: int = 2):
    """Only enrich up to `max_enrich` brand-new notes that are not yet in monitor.db.
    Never fire bulk concurrent requests for already-collected notes, which triggers XHS verifyType=124.
    """
    if not posts or not cookie_str or max_enrich <= 0:
        return
    with contextlib.suppress(Exception):
        known_ids = _load_known_enriched_ids()
        candidates = [
            p for p in posts
            if p.get("platform_id") not in known_ids
            and not (p.get("comments") or p.get("favorites") or p.get("shares"))
        ][:max_enrich]
        if not candidates:
            return

        import httpx
        from download_xhs import parse_initial_state_html

        headers = {
            "User-Agent": ua,
            "Cookie": cookie_str,
            "Referer": "https://www.xiaohongshu.com/",
        }
        async with httpx.AsyncClient(timeout=10, follow_redirects=True, headers=headers) as client:
            for idx, p in enumerate(candidates):
                if idx > 0:
                    await asyncio.sleep(random.uniform(1.2, 2.0))
                with contextlib.suppress(Exception):
                    resp = await client.get(p["url"])
                    if resp.status_code != 200 or "/website-login/captcha" in str(resp.url):
                        break
                    note = parse_initial_state_html(resp.text, p["platform_id"])
                    if not isinstance(note, dict):
                        continue
                    info = note.get("interactInfo") or note.get("interact_info") or {}
                    if isinstance(info, dict):
                        p["likes"] = max(p.get("likes", 0), parse_metric(info.get("likedCount") or info.get("liked_count")))
                        p["favorites"] = parse_metric(info.get("collectedCount") or info.get("collected_count"))
                        p["comments"] = parse_metric(info.get("commentCount") or info.get("comment_count"))
                        p["shares"] = parse_metric(
                            info.get("shareCount") or info.get("share_count") or info.get("sharedCount") or info.get("shared_count")
                        )
                    created = note.get("time") or note.get("lastUpdateTime")
                    if isinstance(created, (int, float)) and created > 0 and not p.get("published_at"):
                        ts = created / 1000.0 if created > 1e11 else float(created)
                        p["published_at"] = datetime.fromtimestamp(ts, timezone.utc).isoformat()


async def run_collect(args):
    global STAGE
    uid = canonical_id(args.url)
    base_url = f"https://www.xiaohongshu.com/user/profile/{uid}"
    target_url = base_url
    parsed = urlparse(args.url.strip())
    if parsed.scheme in ("http", "https") and parsed.netloc in ("www.xiaohongshu.com", "xiaohongshu.com") and parsed.query:
        target_url = f"{base_url}?{parsed.query}"

    from playwright.async_api import async_playwright

    creds = load_credentials(args.credentials_file)
    default_ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    ua = re.sub(r"HeadlessChrome/", "Chrome/", creds[1] if creds else default_ua)

    async with async_playwright() as pw:
        STAGE = "启动浏览器内核"
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=args.profile,
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-first-run"],
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            user_agent=ua,
        )
        try:
            await context.add_init_script(STEALTH_INIT_SCRIPT)
            if creds and creds[2]:
                await context.add_cookies(creds[2])
            page = context.pages[0] if context.pages else await context.new_page()
            res = await collect_from_browser(page, target_url, args.max_items)
            if not res.get("posts") and target_url != base_url:
                # Retry without potentially stale xsec_token query parameter
                res = await collect_from_browser(page, base_url, args.max_items)
            if res.get("posts"):
                await save_credentials_from_context(context, page, args.credentials_file, ua)
                with contextlib.suppress(Exception):
                    expires = login_expires_at(await context.cookies("https://www.xiaohongshu.com"))
                    if expires:
                        res["login_expires_at"] = expires
            cookie_str = creds[0] if creds else ""
            if not cookie_str:
                with contextlib.suppress(Exception):
                    cks = await context.cookies(["https://www.xiaohongshu.com"])
                    cookie_str = "; ".join(
                        f"{c['name']}={c['value']}"
                        for c in cks
                        if c.get("name") and c.get("name") not in TRANSIENT_COOKIE_NAMES
                    )
            await enrich_posts_metrics(res.get("posts") or [], cookie_str, ua)
            return res
        finally:
            await context.close()


async def run_login(args):
    global STAGE
    STAGE = "打开小红书专用登录/验证窗口"
    from playwright.async_api import async_playwright

    creds = None
    with contextlib.suppress(Exception):
        creds = load_credentials(args.credentials_file)
    default_ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    ua = re.sub(r"HeadlessChrome/", "Chrome/", creds[1] if creds else default_ua)

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=args.profile,
            headless=False,
            args=["--disable-blink-features=AutomationControlled", "--no-first-run"],
            viewport={"width": 1280, "height": 820},
            locale="zh-CN",
            user_agent=ua,
        )
        try:
            await context.add_init_script(STEALTH_INIT_SCRIPT)
            if creds and creds[2]:
                await context.add_cookies(creds[2])
            page = context.pages[0] if context.pages else await context.new_page()
            await goto_with_retry(page, "https://www.xiaohongshu.com/explore")
            with contextlib.suppress(Exception):
                await page.bring_to_front()

            # Poll for login / verification completion up to 3 minutes
            for _ in range(90):
                if await logged_in(context, page):
                    await save_credentials_from_context(context, page, args.credentials_file, ua)
                    return {"ok": True, "message": "小红书登录/安全验证成功，凭据已自动续期保存"}
                await asyncio.sleep(2)

            raise ValueError("登录或扫码验证超时，请重新打开窗口并用小红书 APP 扫码")
        finally:
            await context.close()


async def run_resolve(args):
    global STAGE
    STAGE = "正在解析小红书博主身份"
    query = (args.url or "").strip()
    if not query:
        raise ValueError("请输入小红书博主昵称、分享短链或主页链接")

    from urllib.parse import urlencode
    from playwright.async_api import async_playwright

    creds = load_credentials(args.credentials_file)
    url_match = re.search(r"https?://[^\s<>\"'，。]+", query)

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=args.profile,
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-first-run"],
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            user_agent=re.sub(r"HeadlessChrome/", "Chrome/", creds[1] if creds else "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"),
        )
        try:
            await context.add_init_script(STEALTH_INIT_SCRIPT)
            if creds and creds[2]:
                await context.add_cookies(creds[2])
            page = context.pages[0] if context.pages else await context.new_page()

            if url_match:
                raw_url = url_match.group(0)
                await goto_with_retry(page, raw_url)
                for _ in range(20):
                    try:
                        if await page.evaluate("() => !!window.__INITIAL_STATE__"):
                            break
                    except Exception:
                        pass
                    await asyncio.sleep(0.4)
                final_url = page.url
                m_prof = re.search(r"/user/profile/([a-fA-F0-9]{24})", final_url)
                if m_prof:
                    uid = m_prof.group(1).lower()
                    parsed_final = urlparse(final_url)
                    hp = f"https://www.xiaohongshu.com/user/profile/{uid}"
                    if parsed_final.query:
                        hp = f"{hp}?{parsed_final.query}"
                    return {"user_id": uid, "homepage_url": hp}
                # Check if it's a note detail page and extract author userId
                res = await page.evaluate(STATE_SCRIPT) or {}
                details = res.get("noteDetailMap") or {}
                for _, d in details.items():
                    if isinstance(d, dict):
                        note = d.get("note") or {}
                        u = note.get("user") or {}
                        uid = str(u.get("userId") or u.get("user_id") or "").lower()
                        if ID_RE.fullmatch(uid):
                            token = str(u.get("xsecToken") or u.get("xsec_token") or "").strip()
                            hp = f"https://www.xiaohongshu.com/user/profile/{uid}"
                            if token:
                                hp = f"{hp}?{urlencode({'xsec_token': token, 'xsec_source': 'pc_note'})}"
                            return {"user_id": uid, "nickname": str(u.get("nickname") or u.get("nickName") or ""), "homepage_url": hp}
                raise ValueError("未能从该分享链接识别出博主主页，请在手机小红书进入博主主页点右上角 ··· → 分享 → 复制链接")

            # Otherwise search by nickname / keyword
            search_url = "https://www.xiaohongshu.com/search_result?" + urlencode({"keyword": query, "source": "web_explore_feed"})
            await goto_with_retry(page, search_url)
            for _ in range(25):
                try:
                    res = await page.evaluate(STATE_SCRIPT)
                    if isinstance(res, dict) and (res.get("searchFeeds") or res.get("searchUsers")):
                        break
                except Exception:
                    pass
                await asyncio.sleep(0.5)

            res = await page.evaluate(STATE_SCRIPT) or {}
            candidates = []

            def add_candidate(uid_val, name_val, token_val="", source_val="pc_search"):
                uid_s = str(uid_val or "").strip().lower()
                name_s = str(name_val or "").strip()
                if not ID_RE.fullmatch(uid_s):
                    return
                hp = f"https://www.xiaohongshu.com/user/profile/{uid_s}"
                if token_val:
                    hp = f"{hp}?{urlencode({'xsec_token': str(token_val).strip(), 'xsec_source': source_val})}"
                candidates.append((uid_s, name_s, hp))

            for u in res.get("searchUsers") or []:
                if isinstance(u, dict):
                    add_candidate(u.get("id") or u.get("userId") or u.get("user_id"), u.get("name") or u.get("nickname") or u.get("nickName"), u.get("xsecToken") or u.get("xsec_token"))

            for item in res.get("searchFeeds") or []:
                if isinstance(item, dict):
                    card = item.get("noteCard") or item.get("note_card") or item
                    u = card.get("user") or {}
                    if isinstance(u, dict):
                        add_candidate(u.get("userId") or u.get("user_id"), u.get("nickname") or u.get("nickName"), u.get("xsecToken") or u.get("xsec_token"))

            # Prefer exact nickname match, then substring match
            for uid_s, name_s, hp in candidates:
                if name_s == query:
                    return {"user_id": uid_s, "nickname": name_s, "homepage_url": hp}
            for uid_s, name_s, hp in candidates:
                if query in name_s or (name_s and name_s in query):
                    return {"user_id": uid_s, "nickname": name_s, "homepage_url": hp}

            if not await logged_in(context, page):
                raise ValueError(
                    f"直接按昵称「{query}」搜索需要先登录小红书：请先点页面右上角「连接小红书 / Cookie」扫码登录；"
                    f"或者在手机小红书打开「{query}」主页 → 点右上角「···」→「分享」→「复制链接」粘贴到这里"
                )
            raise ValueError(f"未搜到小红书博主「{query}」，请在手机小红书打开该博主主页 → 点右上角「···」→「分享」→「复制链接」粘贴到这里")
        finally:
            await context.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["doctor", "login", "collect", "resolve"], default="doctor")
    p.add_argument("--profile", default=str(ROOT / ".local" / "xhs-profile"))
    p.add_argument("--url", default="")
    p.add_argument("--max-items", type=int, default=100)
    p.add_argument("--credentials-file", default=str(ROOT / ".local" / "xhs-credentials.json"))
    args = p.parse_args()

    if not 1 <= args.max_items <= 500:
        p.error("max-items must be 1..500")

    try:
        if args.mode == "doctor":
            with contextlib.redirect_stdout(sys.stderr):
                from playwright.async_api import async_playwright  # noqa: F401
            print(json.dumps({"ok": True, "platform": "xhs", "engine": "playwright"}))
        elif args.mode == "login":
            res = asyncio.run(run_login(args))
            print(json.dumps(res, ensure_ascii=False))
        elif args.mode == "resolve":
            res = asyncio.run(run_resolve(args))
            print(json.dumps(res, ensure_ascii=False))
        elif args.mode == "collect":
            if not args.url:
                raise ValueError("请指定博主主页链接 --url")
            res = asyncio.run(run_collect(args))
            print(json.dumps(res, ensure_ascii=False))
    except (KeyboardInterrupt, asyncio.CancelledError):
        print(json.dumps({"error": "任务已取消"}, ensure_ascii=False))
        sys.exit(1)
    except Exception as exc:
        msg = str(exc) if isinstance(exc, ValueError) else f"{STAGE}失败（{type(exc).__name__}）：{exc}"
        print(json.dumps({"error": msg}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
