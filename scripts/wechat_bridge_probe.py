"""Bounded, read-only verification of a local wx_channel bridge.

Only whitelisted business fields are written to the report. No cookies, signed
media URLs, session tokens or raw responses are saved. Does not install or start
the bridge, modify certificates, or write into the application database.
"""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

import httpx


class ProbeError(Exception):
    pass


def local_url(value):
    parsed = urlsplit(value)
    try:
        loopback = ipaddress.ip_address(parsed.hostname or "").is_loopback
    except ValueError:
        loopback = parsed.hostname == "localhost"
    if (parsed.scheme != "http" or not loopback or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ProbeError("桥接地址必须是本机 HTTP 地址，不能携带凭据或路径")
    return value.rstrip("/")


def unwrap(value):
    for _ in range(7):
        if not isinstance(value, dict):
            raise ProbeError("桥接响应不是 JSON 对象")
        if value.get("success") is False:
            raise ProbeError("桥接返回失败，请检查微信页面和桥接日志")
        for key in ("code", "errCode", "errcode"):
            if key in value and value[key] is not None and str(value[key]) != "0":
                raise ProbeError("桥接或微信返回非零业务码，未采信结果")
        for key in ("BaseResponse", "baseResponse", "baseResp"):
            base = value.get(key)
            if isinstance(base, dict) and str(base.get("Ret", base.get("ret", 0))) != "0":
                raise ProbeError("微信拒绝请求，未采信结果")
        if isinstance(value.get("data"), dict):
            value = value["data"]
        else:
            return value
    raise ProbeError("桥接响应嵌套过深")


def identity(value, field):
    # JSON numeric IDs must remain integers, never pass through float64.
    raw = value.get(field)
    if isinstance(raw, bool) or not isinstance(raw, (str, int)) or not str(raw):
        raise ProbeError(f"视频缺少有效的 {field}")
    return str(raw)


def count(value, field):
    raw = value.get(field)
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise ProbeError(f"互动计数 {field} 不是非负原始整数")
    return raw


def normalize(raw):
    if not isinstance(raw, dict):
        raise ProbeError("视频结构无效")
    contact = raw.get("contact") or {}
    desc = raw.get("objectDesc") or {}
    if not isinstance(contact, dict) or not isinstance(desc, dict):
        raise ProbeError("作者或视频描述结构无效")
    author = identity(contact, "username")
    return {
        "object_id": identity(raw, "id"),
        "author_id": author,
        "author_name": str(contact.get("nickname") or ""),
        "title": str(desc.get("description") or "")[:500],
        "has_nonce": bool(raw.get("objectNonceId")),
        "counts": {key: count(raw, key) for key in ("favCount", "likeCount", "commentCount", "forwardCount")},
    }


class Bridge:
    def __init__(self, base_url, token="", transport=None):
        self.client = httpx.Client(
            base_url=local_url(base_url), timeout=httpx.Timeout(70, connect=3),
            trust_env=False, follow_redirects=False,
            headers={"X-Local-Auth": token} if token else {}, transport=transport,
        )

    def close(self):
        self.client.close()

    def request(self, path, params=None):
        try:
            with self.client.stream("GET", path, params=params) as response:
                if response.status_code in (401, 403):
                    raise ProbeError("桥接授权失败，请配置本项目的节点访问令牌")
                if response.status_code != 200:
                    raise ProbeError(f"桥接 HTTP 状态异常：{response.status_code}")
                chunks, size = [], 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > 8 * 1024 * 1024:
                        raise ProbeError("桥接响应超过 8MiB，已停止")
                    chunks.append(chunk)
            return unwrap(json.loads(b"".join(chunks)))
        except httpx.HTTPError:
            raise ProbeError("无法连接本机桥接；请先启动桥接并打开微信视频号页面") from None
        except (ValueError, UnicodeError):
            raise ProbeError("桥接未返回有效 JSON") from None


def probe(bridge, keyword, per_page=2):
    if not keyword.strip() or len(keyword.encode("utf-8")) > 100 or not 1 <= per_page <= 3:
        raise ProbeError("请输入不超过100字节的关键词，每页核验1至3条")
    report = {"ok": False, "keyword": keyword, "pages": [], "details": [], "checks": {}}
    state = bridge.request("/api/channels/status")
    clients = state.get("client_list") or []
    if not isinstance(clients, list):
        raise ProbeError("桥接状态缺少有效客户端列表")
    if sum(bool(c.get("fresh")) for c in clients if isinstance(c, dict)) > 1:
        raise ProbeError("检测到多个活跃视频号页面，请只保留一个执行会话")
    caps = {kind: isinstance(state.get(f"{kind}_ready_clients"), int)
            and state[f"{kind}_ready_clients"] > 0 for kind in ("search", "profile")}
    report["capabilities"] = caps
    if not all(caps.values()):
        raise ProbeError("桥接在线，但搜索或详情能力未就绪；请打开一个视频号独立窗口并刷新")
    cursor, seen_cursors, seen_ids = "", set(), set()
    for page_number in (1, 2):
        data = bridge.request("/api/channels/feed/search", {"keyword": keyword, "next_marker": cursor})
        items = data.get("objectList", data.get("object"))
        if not isinstance(items, list) or not items:
            raise ProbeError(f"第{page_number}页没有有效视频列表，未当作采集成功")
        next_cursor = ""
        for key in ("lastBuffer", "lastBuff", "nextMarker"):
            value = data.get(key)
            if isinstance(value, str) and value:
                next_cursor = value
                break
            if value is not None and not isinstance(value, str):
                raise ProbeError("分页游标格式无效")
        if next_cursor and (next_cursor == cursor or next_cursor in seen_cursors):
            raise ProbeError("分页游标重复，已停止")
        if next_cursor:
            seen_cursors.add(next_cursor)
        samples = []
        page_new = 0
        for raw in items:
            video_id = identity(raw, "id")
            if video_id in seen_ids:
                continue
            seen_ids.add(video_id)
            page_new += 1
            if len(samples) >= per_page:
                continue
            listed = normalize(raw)
            nonce = raw.get("objectNonceId")
            if not isinstance(nonce, str) or not nonce:
                raise ProbeError("搜索结果缺少作品 nonce，无法校验详情")
            detail_data = bridge.request("/api/channels/feed/profile", {"object_id": video_id, "nonce_id": nonce})
            detail = detail_data.get("object") or detail_data.get("feed") or detail_data
            if isinstance(detail, list):
                detail = detail[0] if len(detail) == 1 else None
            verified = normalize(detail)
            if (verified["object_id"] != listed["object_id"]
                    or verified["author_id"] != listed["author_id"]):
                raise ProbeError("详情与搜索结果的作品或作者身份不一致，已停止")
            # Keep each raw field name; do not guess thumb/heart semantics.
            report["details"].append({
                **verified,
                "counts_complete": all(v is not None for v in verified["counts"].values()),
                "search_counts": listed["counts"],
                "count_changes": {key: verified["counts"][key] != val for key, val in listed["counts"].items()
                                  if val is not None and verified["counts"][key] is not None},
            })
            samples.append(listed)
        if not page_new:
            raise ProbeError("下一页全部为重复作品，未通过翻页验证")
        report["pages"].append({"page": page_number, "returned_count": len(items),
                                "new_count": page_new, "samples": samples,
                                "has_next": bool(next_cursor),
                                "cursor_sha256": hashlib.sha256(next_cursor.encode()).hexdigest() if next_cursor else ""})
        if page_number == 1 and not next_cursor:
            raise ProbeError("第一页没有下一页游标，请换一个结果较多的关键词验证翻页")
        cursor = next_cursor
    report["checks"] = {"two_pages": True, "detail_identity": True,
                        "counts_complete": all(d["counts_complete"] for d in report["details"]),
                        "metric_semantics_verified": False,
                        "share_verified": False, "download_verified": False}
    report["ok"] = report["checks"]["counts_complete"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:2026")
    parser.add_argument("--keyword", default="风景")
    parser.add_argument("--per-page", type=int, default=2)
    parser.add_argument("--token-file", default=".local/wx-bridge/token")
    parser.add_argument("--output", default=".local/wx-bridge/probe-report.json")
    args = parser.parse_args()
    bridge = None
    try:
        token = os.getenv("AUTOMONEY_WECHAT_BRIDGE_TOKEN", "")
        token_path = Path(args.token_file)
        if not token and token_path.is_file():
            if token_path.stat().st_size > 4096:
                raise ProbeError("桥接令牌文件大小异常")
            token = token_path.read_text(encoding="utf-8").strip()
        bridge = Bridge(args.base_url, token)
        report = probe(bridge, args.keyword, args.per_page)
    except ProbeError as error:
        report = {"ok": False, "error": str(error)}
    finally:
        if bridge:
            bridge.close()
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
