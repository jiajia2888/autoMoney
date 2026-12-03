"""Inventory the pinned official JS and optionally sample the authorized local bridge.

No login, native interception, certificate install, or WeChat process changes.
Raw evidence is encrypted. Standard output and report contain structural metadata.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.client_protocol_probe import SOURCE_URL, checked_navigation_url, field_shapes, numeric_code, save_encrypted, source_inventory
from app.db import Node, Video
from app.security import cipher


def main():
    parser = argparse.ArgumentParser(description="视频号客户端协议只读验证")
    parser.add_argument("--source", type=Path, default=ROOT / ".cache/client-protocol" / SOURCE_URL.rsplit("/", 1)[-1])
    parser.add_argument("--fetch-source", action="store_true", help="下载固定文件名的微信官方公开 JS")
    parser.add_argument("--sample", action="store_true", help="请求本机已授权节点状态及数据库中一个公开视频的首屏评论")
    parser.add_argument("--replay-navigation", action="store_true", help="使用空 Cookie 的独立 HTTP 客户端重放当前页面 URL 一次")
    parser.add_argument("--video-id", default="15013471041090226465")
    args = parser.parse_args()
    if args.replay_navigation and not args.sample:
        parser.error("--replay-navigation requires --sample")
    data_dir = ROOT / "data"
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    output = data_dir / "client-protocol" / run_id
    output.mkdir(parents=True, exist_ok=False)
    report = {"recorded_at": datetime.now(timezone.utc).isoformat(), "native_envelope_captured": False, "native_wire_auth_captured": False}
    try:
        if args.fetch_source:
            with httpx.Client(trust_env=False, timeout=25) as client:
                response = client.get(SOURCE_URL)
                response.raise_for_status()
            source_inventory(response.content)  # Validate before updating cached source.
            args.source.parent.mkdir(parents=True, exist_ok=True)
            args.source.write_bytes(response.content)
        report["source"] = source_inventory(args.source.read_bytes())
        if args.sample:
            engine = create_engine("sqlite:///" + str(data_dir / "channels.db"))
            try:
                with Session(engine) as session:
                    node = session.scalar(select(Node).where(Node.base_url == "http://127.0.0.1:2026"))
                    video = session.get(Video, args.video_id)
                    if node is None or video is None or not video.nonce_id:
                        raise ValueError("Known local node or collected video missing")
                    secret = cipher(data_dir).decrypt(node.secret.encode()).decode()
                    with httpx.Client(base_url=node.base_url, headers={"X-Local-Auth": secret}, trust_env=False, timeout=45) as bridge:
                        response = bridge.get("/api/channels/status")
                        response.raise_for_status()
                        status = response.json()
                        save_encrypted(output, "status.enc", status, data_dir)
                        report["bridge"] = {k: status.get("data", {}).get(k) for k in ("connected", "ready_clients", "comment_ready_clients")}
                        response = bridge.get("/api/channels/feed/comment/list", params={"object_id": video.id, "nonce_id": video.nonce_id})
                        response.raise_for_status()
                        comments = response.json()
                        save_encrypted(output, "comments.enc", comments, data_dir)
                        inner = comments.get("data", {})
                        body = inner.get("data", {})
                        report["comments"] = {
                            "http_status": response.status_code,
                            "outer_code": numeric_code(comments.get("code")),
                            "inner_err_code": numeric_code(inner.get("errCode")),
                            "count": len(body.get("commentInfo", [])),
                            "payload_shape": field_shapes(inner.get("payload", {})),
                            "response_fields": sorted(body),
                            "nonempty_cursor": bool(body.get("lastBuffer")),
                        }
            finally:
                engine.dispose()
            if args.replay_navigation:
                clients = status.get("data", {}).get("client_list", [])
                href = next((item.get("href") for item in clients if item.get("href")), "")
                checked_navigation_url(href)
                parts = urlsplit(href)
                # This is a web navigation experiment, NOT a replay of native CGI transport.
                with httpx.Client(trust_env=False, follow_redirects=False, timeout=25, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"}) as web:
                    response = web.get(href)
                    try:
                        body = response.json()
                    except ValueError:
                        body = None
                    save_encrypted(output, "navigation.enc", {"url": href, "status": response.status_code, "headers": dict(response.headers), "body": response.text, "cookies": [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path} for c in web.cookies.jar]}, data_dir)
                    report["navigation_replay"] = {
                        "path": parts.path,
                        "query_fields": {k: len(v) for k, v in parse_qsl(parts.query)},
                        "http_status": response.status_code,
                        "err_code": numeric_code(body.get("errCode")) if isinstance(body, dict) else None,
                        "received_cookie_names": sorted({c.name for c in web.cookies.jar}),
                        "used_system_proxy": False,
                        "matched_native_user_agent": False,
                        "experiment": "Current page URL in independent HTTP client; no native CGI replay",
                    }
    except Exception as error:
        # Exception messages can embed complete URLs or credentials.
        report["failure"] = {"type": type(error).__name__}
    path = output / "report.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(path), **report}, ensure_ascii=False, indent=2))
    return 1 if "failure" in report else 0


if __name__ == "__main__":
    raise SystemExit(main())
