"""Collect an explicitly marked comment call from the temporary observer bridge.

Never print captured values. Raw observations are encrypted with the app key.
--replay-page tries only web navigation with the observed UA and JS-visible Cookie;
it does not claim to implement or replay the native comment transport.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.client_protocol_probe import checked_navigation_url, field_shapes, numeric_code, save_encrypted
from app.db import Node, Video
from app.security import cipher


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video-id", default="15013471041090226465")
    parser.add_argument("--replay-page", action="store_true")
    args = parser.parse_args()
    data_dir = ROOT / "data"
    directory = data_dir / "client-protocol" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-native-" + uuid4().hex[:8])
    directory.mkdir(parents=True, exist_ok=False)
    report = {"recorded_at": datetime.now(timezone.utc).isoformat(), "native_envelope_captured": False, "native_wire_auth_captured": False}
    engine = create_engine("sqlite:///" + str(data_dir / "channels.db"))
    try:
        with Session(engine) as session:
            node = session.scalar(select(Node).where(Node.base_url == "http://127.0.0.1:2026"))
            video = session.get(Video, args.video_id)
            if node is None or video is None:
                raise ValueError("Known local node or video missing")
            secret = cipher(data_dir).decrypt(node.secret.encode()).decode()
            with httpx.Client(base_url=node.base_url, headers={"X-Local-Auth": secret}, trust_env=False, timeout=65) as bridge:
                response = bridge.get("/api/channels/feed/comment/list", params={"object_id": video.id, "nonce_id": video.nonce_id, "next_marker": "__protocol_probe__"})
                response.raise_for_status()
                raw = response.json()
        save_encrypted(directory, "native-observation.enc", raw, data_dir)
        inner = raw.get("data", {})
        report["outer_code"] = numeric_code(raw.get("code"))
        report["inner_err_code"] = numeric_code(inner.get("errCode"))
        probe = inner.get("__protocol_probe__")
        if not probe:
            report["state"] = "observer_not_loaded_refresh_required"
        else:
            report["state"] = "captured"
            report["hook_installed"] = probe.get("hook_installed")
            report["need_login"] = probe.get("need_login")
            report["separate_api"] = probe.get("separate_api")
            report["user_agent"] = probe.get("user_agent")
            report["js_cookie_names"] = sorted({part.split("=", 1)[0].strip() for part in probe.get("js_cookie", "").split(";") if "=" in part})
            report["base_request_shape"] = field_shapes(probe.get("base_request"))
            report["h5_auth_token_after_shape"] = field_shapes(probe.get("h5_auth_token_after"))
            report["comment_count"] = len(inner.get("data", {}).get("commentInfo", []))
            report["native_calls"] = []
            for call in probe.get("calls", []):
                params = call.get("params", {})
                callback = call.get("response", {})
                entry = {"name": call.get("name"), "params_shape": field_shapes(params), "response_shape": field_shapes(callback), "jsapi_ret": numeric_code(callback.get("jsapi_resp", {}).get("ret"))}
                if call.get("name") == "finderH5ExtTransfer":
                    report["native_envelope_captured"] = True
                    entry["cgi_cmdid"] = numeric_code(params.get("cgi_cmdid"))
                    entry["scope"] = params.get("scope") if params.get("scope") in ("finderInteraction", "finderLive", "finderProfile") else None
                    entry["business_shape"] = field_shapes(json.loads(params["req_json"]))
                report["native_calls"].append(entry)
            if args.replay_page:
                href = checked_navigation_url(probe["href"])
                parts = urlsplit(href)
                headers = {"User-Agent": probe["user_agent"]}
                if probe.get("js_cookie"):
                    headers["Cookie"] = probe["js_cookie"]
                with httpx.Client(headers=headers, trust_env=False, follow_redirects=False, timeout=25) as web:
                    response = web.get(href)
                    save_encrypted(directory, "navigation-with-observed-context.enc", {"url": href, "headers": dict(response.headers), "status": response.status_code, "body": response.text}, data_dir)
                    try:
                        body = response.json()
                    except ValueError:
                        body = None
                    report["navigation_replay"] = {"path": parts.path, "query_fields": {k: len(v) for k,v in parse_qsl(parts.query)}, "used_observed_user_agent": True, "used_js_visible_cookie": bool(probe.get("js_cookie")), "complete_original_headers_captured": False, "http_status": response.status_code, "err_code": numeric_code(body.get("errCode")) if isinstance(body, dict) else None, "received_cookie_names": sorted({c.name for c in web.cookies.jar}), "native_cgi_replayed": False}
    except Exception as error:
        report["failure"] = {"type": type(error).__name__}
    finally:
        engine.dispose()
    output = directory / "report.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(output), **report}, ensure_ascii=False, indent=2))
    return 1 if "failure" in report or report.get("state") != "captured" else 0


if __name__ == "__main__":
    raise SystemExit(main())
