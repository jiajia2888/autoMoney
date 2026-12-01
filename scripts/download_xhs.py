"""Download an authorized Xiaohongshu video note or extract full note text.

Uses saved Xiaohongshu credentials (.local/xhs-credentials.json) or persistent profile (.local/xhs-profile).
Video files are published only after bounded streaming and ffprobe verification.
"""
from __future__ import annotations
import argparse
import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urljoin, urlsplit

from xhs_collector import load_credentials, ROOT
from download_douyin import DownloadError, inspect_media, MAX_BYTES

XHS_NOTE_RE = re.compile(r"^https://www\.xiaohongshu\.com/(?:explore|discovery/item)/([a-fA-F0-9]{24})(?:\?.*)?$")
XHS_VIDEO_CDN_HOST = "https://sns-video-bd.xhscdn.com"


def note_id(url: str) -> str:
    match = XHS_NOTE_RE.fullmatch(url.strip())
    if not match:
        raise DownloadError("只支持小红书官方笔记链接")
    return match.group(1)


def media_url_allowed(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        return (
            parsed.scheme in ("https", "http")
            and not parsed.username
            and not parsed.password
            and parsed.port in (None, 80, 443)
            and any(host == root or host.endswith("." + root) for root in ("xhscdn.com", "xiaohongshu.com"))
        )
    except ValueError:
        return False


def normalize_cdn_url(url: str) -> str:
    url = url.strip()
    if url.startswith("http://") and ".xhscdn.com/" in url:
        return "https://" + url[len("http://") :]
    return url


def _as_dict(val) -> dict:
    return val if isinstance(val, dict) else {}


def _to_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def extract_video_candidates(note: dict) -> list[str]:
    video_dict = _as_dict(note.get("video"))
    if not video_dict:
        return []
    urls: list[str] = []
    consumer = _as_dict(video_dict.get("consumer"))
    origin_key = consumer.get("originVideoKey") or consumer.get("origin_video_key") or ""
    if origin_key:
        urls.append(f"{XHS_VIDEO_CDN_HOST}/{origin_key}")

    stream = _as_dict(_as_dict(video_dict.get("media")).get("stream"))
    items = [
        item
        for bucket in stream.values()
        if isinstance(bucket, list)
        for item in bucket
        if isinstance(item, dict) and (item.get("masterUrl") or item.get("master_url"))
    ]
    ranked = sorted(
        items,
        key=lambda x: (
            1 if str(x.get("videoCodec") or x.get("video_codec") or "").lower() in ("ef4", "h264", "avc", "avc1") else 0,
            _to_int(x.get("height")),
            _to_int(x.get("avgBitrate") or x.get("avg_bitrate")),
        ),
        reverse=True,
    )
    for item in ranked:
        master = normalize_cdn_url(str(item.get("masterUrl") or item.get("master_url") or ""))
        if master and master not in urls:
            urls.append(master)
        backups = item.get("backupUrls") or item.get("backup_urls") or []
        if isinstance(backups, list):
            for b in backups:
                b_url = normalize_cdn_url(str(b or ""))
                if b_url and b_url not in urls:
                    urls.append(b_url)
    return urls


def parse_initial_state_html(html: str, target_nid: str) -> dict | None:
    m = re.search(r"window\.__INITIAL_STATE__=(\{.*?\})</script>", html, re.S)
    if not m:
        return None
    raw = (
        m.group(1)
        .replace("new Map([])", "{}")
        .replace("new Set([])", "[]")
        .replace("undefined", "null")
    )
    try:
        state = json.loads(raw)
    except Exception:
        return None
    ndm = _as_dict(_as_dict(state.get("note")).get("noteDetailMap"))
    if target_nid in ndm:
        entry = _as_dict(ndm[target_nid])
        note = _as_dict(entry.get("note") or entry)
        if note:
            return note
    for entry in ndm.values():
        entry_d = _as_dict(entry)
        note = _as_dict(entry_d.get("note") or entry_d)
        if note.get("noteId") == target_nid or note.get("note_id") == target_nid or note.get("id") == target_nid:
            return note
    return None


async def fetch_note_detail(url: str, credentials_file: str, profile_dir: str) -> tuple[dict, str]:
    import httpx

    nid = note_id(url)
    creds = load_credentials(credentials_file)
    default_ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ua = creds[1] if creds else default_ua

    if creds:
        cookie_str, ua, _ = creds
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
                resp = await client.get(
                    url,
                    headers={
                        "User-Agent": ua,
                        "Cookie": cookie_str,
                        "Referer": "https://www.xiaohongshu.com/",
                    },
                )
                if resp.status_code == 200:
                    note = parse_initial_state_html(resp.text, nid)
                    if note and (note.get("title") or note.get("desc") or note.get("video") or note.get("imageList")):
                        return note, ua
        except Exception:
            pass

    # Fallback to headless Playwright using credentials or persistent profile
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = None
        context = None
        try:
            if creds:
                _, ua, cookies_list = creds
                try:
                    browser = await pw.chromium.launch(channel="chrome", headless=True, args=["--no-first-run"])
                except Exception:
                    browser = await pw.chromium.launch(headless=True, args=["--no-first-run"])
                context = await browser.new_context(user_agent=ua)
                if cookies_list:
                    await context.add_cookies(cookies_list)
            else:
                prof = Path(profile_dir).resolve()
                prof.mkdir(parents=True, exist_ok=True)
                try:
                    context = await pw.chromium.launch_persistent_context(
                        str(prof), channel="chrome", headless=True, args=["--no-first-run"]
                    )
                except Exception:
                    context = await pw.chromium.launch_persistent_context(
                        str(prof), headless=True, args=["--no-first-run"]
                    )
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await page.wait_for_timeout(1500)
            html = await page.content()
            note = parse_initial_state_html(html, nid)
            if note and (note.get("title") or note.get("desc") or note.get("video") or note.get("imageList")):
                return note, ua
        finally:
            if context:
                with contextlib.suppress(Exception):
                    await context.close()
            if browser:
                with contextlib.suppress(Exception):
                    await browser.close()

    raise DownloadError("未能读取小红书笔记详情，请确认小红书已连接且原笔记可正常访问")


async def stream_xhs_media(client, url: str, target: Path) -> int:
    for _ in range(6):
        url = normalize_cdn_url(url)
        if not media_url_allowed(url):
            raise DownloadError("媒体地址不是允许的小红书 CDN 地址")
        async with client.stream("GET", url) as response:
            if response.status_code in (301, 302, 303, 307, 308):
                url = urljoin(url, response.headers.get("location", ""))
                continue
            if response.status_code != 200:
                raise DownloadError("小红书媒体流请求失败，地址可能过期或受限")
            kind = response.headers.get("content-type", "").split(";")[0].lower()
            if kind not in ("video/mp4", "application/octet-stream", "binary/octet-stream", "application/mp4"):
                raise DownloadError("媒体接口未返回 MP4 视频")
            length = response.headers.get("content-length")
            if length is not None and (not length.isdigit() or int(length) > MAX_BYTES):
                raise DownloadError("媒体大小无效或超过 150MB")
            size = 0
            with target.open("wb") as out:
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise DownloadError("视频超过 150MB，未保存为完成文件")
                    out.write(chunk)
            if size == 0 or (length is not None and size != int(length)):
                raise DownloadError("媒体文件传输不完整")
            return size
    raise DownloadError("媒体重定向次数过多")


def format_note_text(note: dict) -> str:
    title = str(note.get("title") or "").strip()
    desc = str(note.get("desc") or "").strip()
    if title and desc and not desc.startswith(title):
        return f"{title}\n\n{desc}"
    return desc or title


async def _download_xhs(url: str, destination: Path, credentials_file: str, profile_dir: str, ffprobe: str) -> dict:
    import httpx

    nid = note_id(url)
    note, ua = await fetch_note_detail(url, credentials_file, profile_dir)
    raw_type = str(note.get("type") or "normal").lower()
    caption = format_note_text(note)[:20000]
    if raw_type != "video" and not note.get("video"):
        raise DownloadError("该作品为小红书图文笔记（非视频），请点击“提取文案”获取完整图文正文或点“原笔记”查看图片")
    candidates = extract_video_candidates(note)
    if not candidates:
        raise DownloadError("未在小书笔记详情中找到可用视频流地址，请确认登录状态有效")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".xhs-part-", dir=destination.parent) as temp:
        part = Path(temp) / "video.part"
        async with httpx.AsyncClient(
            timeout=45,
            follow_redirects=False,
            headers={"User-Agent": ua, "Referer": "https://www.xiaohongshu.com/", "Accept-Encoding": "identity"},
        ) as client:
            for candidate in candidates[:5]:
                try:
                    size = await stream_xhs_media(client, candidate, part)
                    probe = inspect_media(part, ffprobe)
                    if destination.exists():
                        destination.unlink(missing_ok=True)
                    os.link(part, destination)
                    return {
                        "file": str(destination),
                        "platform_id": nid,
                        "bytes": size,
                        "caption": caption,
                        "probe": probe,
                    }
                except (DownloadError, httpx.HTTPError):
                    part.unlink(missing_ok=True)
    raise DownloadError("小红书视频流下载或完整性校验失败，请重试")


def download_xhs_video(url: str, destination: Path | str, credentials_file: str, profile_dir: str, ffprobe: str | None = None) -> dict:
    note_id(url)
    ffprobe = ffprobe or shutil.which("ffprobe")
    if not ffprobe:
        raise DownloadError("缺少 ffprobe，无法验证下载文件")
    return asyncio.run(
        asyncio.wait_for(
            _download_xhs(url, Path(destination).resolve(), credentials_file, profile_dir, ffprobe),
            180,
        )
    )


def extract_xhs_note(url: str, credentials_file: str, profile_dir: str) -> dict:
    nid = note_id(url)
    note, _ = asyncio.run(asyncio.wait_for(fetch_note_detail(url, credentials_file, profile_dir), 45))
    text = format_note_text(note).strip()
    if not text:
        raise DownloadError("未提取到小红书笔记正文内容")
    return {
        "platform_id": nid,
        "type": str(note.get("type") or "normal").lower(),
        "title": str(note.get("title") or "").strip(),
        "desc": str(note.get("desc") or "").strip(),
        "text": text,
        "caption": text,
        "srt": "",
        "duration": 0.0,
        "engine": "小红书笔记原文提取",
    }


async def _fetch_xhs_comments(url: str, credentials_file: str, profile_dir: str, max_items: int = 50) -> dict:
    from playwright.async_api import async_playwright

    nid = note_id(url)
    creds = load_credentials(credentials_file)
    default_ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ua = creds[1] if creds else default_ua

    async with async_playwright() as pw:
        browser = None
        context = None
        try:
            if creds:
                _, ua, cookies_list = creds
                browser = await pw.chromium.launch(headless=True)
                context = await browser.new_context(user_agent=ua, viewport={"width": 1280, "height": 900})
                if cookies_list:
                    await context.add_cookies(cookies_list)
            else:
                prof = Path(profile_dir).resolve()
                prof.mkdir(parents=True, exist_ok=True)
                context = await pw.chromium.launch_persistent_context(
                    str(prof), headless=True, viewport={"width": 1280, "height": 900}
                )
            page = context.pages[0] if context.pages else await context.new_page()
            await page.goto(url, wait_until="commit", timeout=20000)
            for _ in range(16):
                await page.wait_for_timeout(500)
                has_ndm = await page.evaluate(
                    """(targetId) => {
                        const s = window.__INITIAL_STATE__;
                        const unref = v => (v && (v.value !== undefined ? v.value : v._value !== undefined ? v._value : v));
                        const m = unref(s?.note?.noteDetailMap) || {};
                        const entry = m[targetId] || Object.values(m).find(x => unref(x?.note)?.noteId === targetId);
                        if (!entry) return false;
                        const c = unref(entry.comments);
                        return Array.isArray(c?.list) && (c.list.length > 0 || c.firstRequestFinish === true);
                    }""",
                    nid,
                )
                if has_ndm:
                    break

            # Scroll comment container up to 3 times if more comments exist
            for _ in range(3):
                state_info = await page.evaluate(
                    """(targetId) => {
                        const s = window.__INITIAL_STATE__;
                        const unref = v => (v && (v.value !== undefined ? v.value : v._value !== undefined ? v._value : v));
                        const m = unref(s?.note?.noteDetailMap) || {};
                        const entry = m[targetId] || Object.values(m).find(x => unref(x?.note)?.noteId === targetId);
                        const c = unref(entry?.comments) || {};
                        const list = Array.isArray(c.list) ? c.list : [];
                        return { count: list.length, hasMore: !!c.hasMore };
                    }""",
                    nid,
                )
                if not state_info.get("hasMore") or state_info.get("count", 0) >= max_items:
                    break
                await page.evaluate(
                    """() => {
                        const scroller = document.querySelector('.note-scroller, .interaction-container, .comments-container');
                        if (scroller) scroller.scrollTop = scroller.scrollHeight;
                        else window.scrollBy(0, 800);
                    }"""
                )
                await page.wait_for_timeout(900)

            raw_data = await page.evaluate(
                """(targetId) => {
                    const s = window.__INITIAL_STATE__;
                    const unref = v => (v && (v.value !== undefined ? v.value : v._value !== undefined ? v._value : v));
                    const m = unref(s?.note?.noteDetailMap) || {};
                    const entry = m[targetId] || Object.values(m).find(x => unref(x?.note)?.noteId === targetId) || {};
                    const note = unref(entry.note) || {};
                    const c = unref(entry.comments) || {};
                    return {
                        interactInfo: note.interactInfo || {},
                        list: Array.isArray(c.list) ? c.list : []
                    };
                }""",
                nid,
            )
            from xhs_collector import parse_metric

            info = _as_dict(raw_data.get("interactInfo"))
            items = []
            for c in (raw_data.get("list") or [])[:max_items]:
                if not isinstance(c, dict):
                    continue
                u = _as_dict(c.get("userInfo") or c.get("user_info"))
                subs = []
                for sc in (c.get("subComments") or c.get("sub_comments") or [])[:10]:
                    if not isinstance(sc, dict):
                        continue
                    su = _as_dict(sc.get("userInfo") or sc.get("user_info"))
                    subs.append(
                        {
                            "id": str(sc.get("id") or ""),
                            "nickname": str(su.get("nickname") or "小红书用户"),
                            "content": str(sc.get("content") or "").strip(),
                            "likes": parse_metric(sc.get("likeCount") or sc.get("like_count")),
                            "ip_location": str(sc.get("ipLocation") or sc.get("ip_location") or ""),
                            "create_time": int(sc.get("createTime") or sc.get("create_time") or 0),
                        }
                    )
                items.append(
                    {
                        "id": str(c.get("id") or ""),
                        "nickname": str(u.get("nickname") or "小红书用户"),
                        "content": str(c.get("content") or "").strip(),
                        "likes": parse_metric(c.get("likeCount") or c.get("like_count")),
                        "ip_location": str(c.get("ipLocation") or c.get("ip_location") or ""),
                        "create_time": int(c.get("createTime") or c.get("create_time") or 0),
                        "sub_comments": subs,
                    }
                )
            return {
                "platform_id": nid,
                "total": parse_metric(info.get("commentCount") or info.get("comment_count")) or len(items),
                "likes": parse_metric(info.get("likedCount") or info.get("liked_count")),
                "favorites": parse_metric(info.get("collectedCount") or info.get("collected_count")),
                "shares": parse_metric(info.get("shareCount") or info.get("share_count") or info.get("sharedCount")),
                "comments": items,
            }
        finally:
            if context:
                with contextlib.suppress(Exception):
                    await context.close()
            if browser:
                with contextlib.suppress(Exception):
                    await browser.close()


def extract_xhs_comments(url: str, credentials_file: str, profile_dir: str) -> dict:
    note_id(url)
    return asyncio.run(asyncio.wait_for(_fetch_xhs_comments(url, credentials_file, profile_dir), 45))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--extract-note", action="store_true")
    parser.add_argument("--extract-comments", action="store_true")
    parser.add_argument("--output-dir", default=str(ROOT / ".local/downloads/xhs"))
    parser.add_argument("--credentials-file", default=str(ROOT / ".local/xhs-credentials.json"))
    parser.add_argument("--profile", default=str(ROOT / ".local/xhs-profile"))
    args = parser.parse_args()
    try:
        nid = note_id(args.url)
        with contextlib.redirect_stdout(sys.stderr):
            if args.extract_comments:
                result = extract_xhs_comments(args.url, args.credentials_file, args.profile)
            elif args.extract_note:
                result = extract_xhs_note(args.url, args.credentials_file, args.profile)
            else:
                target = Path(args.output_dir) / f"{nid}.mp4"
                result = download_xhs_video(args.url, target, args.credentials_file, args.profile)
        print(json.dumps(result, ensure_ascii=False))
    except (DownloadError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
    except Exception:
        print(json.dumps({"error": "小红书下载或正文提取失败，请检查小红书登录状态"}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
