"""One comment + one reply test, with readback and cleanup; no automatic write retries.

prepare creates an encrypted, time-limited plan. run defaults to preview only.
run --publish-test performs the explicitly authorized public test and cleans it up.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import sys
import time
from urllib.parse import quote
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.db import Node, Video
from app.security import cipher
from app.bridge import unwrap


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--video-id", default="15013471041090226465")
    run = sub.add_parser("run")
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--publish-test", action="store_true")
    cleanup = sub.add_parser("verify-cleanup")
    cleanup.add_argument("--plan", type=Path, required=True)
    cleanup.set_defaults(publish_test=False)
    args = parser.parse_args()
    data_dir = ROOT / "data"
    encryption = cipher(data_dir)
    if args.command == "prepare":
        directory = data_dir / "comment-action-probe" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
        directory.mkdir(parents=True, exist_ok=False)
        plan = {"token": secrets.token_urlsafe(32), "video_id": args.video_id, "comment_text": "功能联调测试，请忽略。", "reply_text": "回复功能联调测试，请忽略。", "expires_at": int((time.time() + 3600) * 1000), "operations": {kind: str(uuid4()) for kind in ("post", "reply", "delete_reply", "delete_post")}}
        path = directory / "plan.enc"
        path.write_bytes(encryption.encrypt(json.dumps(plan, ensure_ascii=False).encode()))
        print(json.dumps({"plan": str(path), "video_id": plan["video_id"], "comment_text": plan["comment_text"], "reply_text": plan["reply_text"], "expires_in_seconds": 3600}, ensure_ascii=False))
        return 0
    plan_path = args.plan.resolve()
    if not plan_path.is_relative_to((data_dir / "comment-action-probe").resolve()):
        raise ValueError("Plan must be a local test plan")
    plan = json.loads(encryption.decrypt(plan_path.read_bytes()))
    output = plan_path.parent
    journal_path = output / "journal.enc"
    journal = json.loads(encryption.decrypt(journal_path.read_bytes())) if journal_path.exists() else {}
    cleanup_only = args.command == "verify-cleanup"
    report = json.loads((output / "report.json").read_text(encoding="utf-8")) if cleanup_only else {"recorded_at": datetime.now(timezone.utc).isoformat(), "live_test_requested": args.publish_test, "actions": {}, "readback": {}, "cleanup": {}}
    engine = create_engine("sqlite:///" + str(data_dir / "channels.db"))
    def save_journal():
        temporary = output / "journal.tmp"
        temporary.write_bytes(encryption.encrypt(json.dumps(journal, ensure_ascii=False).encode()))
        temporary.replace(journal_path)
    try:
        with Session(engine) as session:
            node = session.scalar(select(Node).where(Node.base_url == "http://127.0.0.1:2026"))
            video = session.get(Video, plan["video_id"])
            if node is None or video is None or not video.nonce_id:
                raise ValueError("Known local node or video missing")
            secret = encryption.decrypt(node.secret.encode()).decode()
            nonce = video.nonce_id
        with httpx.Client(base_url=node.base_url, headers={"X-Local-Auth": secret}, trust_env=False, timeout=65) as bridge:
            def action(kind, comment_id=""):
                if kind in journal:
                    record = journal[kind]
                    if "response" not in record:
                        raise RuntimeError("Prior write outcome unknown; no automatic retry")
                    raw = record["response"]
                else:
                    body = {"kind": kind, "token": plan["token"], "operation_id": plan["operations"].get(kind), "commit": kind != "preview", "comment_id": comment_id}
                    if kind != "preview":
                        journal[kind] = {"attempted_at": time.time()}
                        save_journal()
                    response = bridge.post("/api/channels/feed/comment/list", json={"object_id": plan["video_id"], "nonce_id": nonce, "next_marker": "__comment_action__:" + quote(json.dumps(body, ensure_ascii=False), safe="")})
                    response.raise_for_status()
                    raw = response.json()
                    if kind == "preview":
                        (output / "preview.enc").write_bytes(encryption.encrypt(json.dumps(raw, ensure_ascii=False).encode()))
                    else:
                        journal[kind]["response"] = raw
                        save_journal()
                inner = raw.get("data", {})
                data = inner.get("data", {})
                base = data.get("BaseResponse") or data.get("baseResponse") or {}
                trace = inner.get("__comment_test__", {})
                report["actions"][kind] = {"outer_code": raw.get("code"), "inner_err_code": inner.get("errCode"), "platform_ret": base.get("Ret", base.get("ret")), "comment_id": str(data.get("commentId") or ""), "native_calls": [{"cgi_cmdid": c.get("cgi_cmdid"), "is_security_check": c.get("is_security_check"), "scope": c.get("scope"), "h5_auth_token_length": len(c.get("h5AuthToken") or "")} for c in trace.get("native_calls", [])]}
                unwrap(raw)
                if kind == "preview":
                    if not data.get("dry_run"):
                        raise RuntimeError("Comment action addon not loaded")
                    samples = data.get("samples", {})
                    report["preview"] = {"dry_run": True, "identity_nickname": data.get("identity", {}).get("nickname"), "identity_role_type": data.get("identity", {}).get("role_type"), "samples": {key: {"cgi_cmdid": value.get("cgi_cmdid"), "is_security_check": value.get("is_security_check"), "scope": value.get("scope"), "business_fields": sorted(json.loads(value["req_json"]))} for key, value in samples.items()}}
                return str(data.get("commentId") or "")
            def readback(wanted_id, parent_id=""):
                marker = ""
                seen = set()
                page_limit = 128 if cleanup_only else 8
                for page_index in range(page_limit):
                    params = {"object_id": plan["video_id"], "nonce_id": nonce, "next_marker": marker}
                    if parent_id:
                        params["comment_id"] = parent_id
                    response = bridge.get("/api/channels/feed/comment/list", params=params)
                    response.raise_for_status()
                    raw = response.json()
                    data = unwrap(raw)
                    if not isinstance(data.get("commentInfo"), list):
                        raise RuntimeError("Unrecognized comment list response")
                    name = "replies" if parent_id else "comments"
                    (output / f"readback-{name}-{time.time_ns()}.enc").write_bytes(encryption.encrypt(json.dumps(raw, ensure_ascii=False).encode()))
                    for comment in data["commentInfo"]:
                        if str(comment.get("commentId")) == wanted_id:
                            return {"found": True, "pages": page_index + 1, "content_matches": comment.get("content") == (plan["reply_text"] if parent_id else plan["comment_text"])}
                    cursor = str(data.get("lastBuffer") or "")
                    if not data["commentInfo"] or not cursor or cursor in seen or data.get("downContinueFlag") == 0:
                        return {"found": False, "pages": page_index + 1, "exhausted": True}
                    seen.add(cursor)
                    marker = cursor
                    time.sleep(.6)
                return {"found": False, "pages": page_limit, "exhausted": False}
            post_id = reply_id = ""
            try:
                if cleanup_only:
                    created = {kind: str(journal.get(kind, {}).get("response", {}).get("data", {}).get("data", {}).get("commentId") or "") for kind in ("post", "reply")}
                    if not all(created.values()):
                        raise RuntimeError("Both recorded test comment IDs are required")
                    report["cleanup"]["reply"] = readback(created["reply"], created["post"])
                    report["cleanup"]["post"] = readback(created["post"])
                    report["cleanup_checked_at"] = datetime.now(timezone.utc).isoformat()
                else:
                    action("preview")
                if args.publish_test:
                    post_id = action("post")
                    if not post_id:
                        raise RuntimeError("Post acknowledgement lacks comment ID; inspect and read back before retry")
                    report["readback"]["post"] = readback(post_id)
                    reply_id = action("reply")
                    if not reply_id:
                        raise RuntimeError("Reply acknowledgement lacks comment ID; inspect and read back before retry")
                    report["readback"]["reply"] = readback(reply_id, post_id)
            finally:
                if reply_id:
                    try:
                        action("delete_reply", reply_id)
                        report["cleanup"]["reply"] = readback(reply_id, post_id)
                    except Exception as error:
                        report["cleanup"]["reply_error"] = type(error).__name__
                if post_id:
                    try:
                        action("delete_post", post_id)
                        report["cleanup"]["post"] = readback(post_id)
                    except Exception as error:
                        report["cleanup"]["post_error"] = type(error).__name__
            if args.publish_test or cleanup_only:
                report["verified"] = all(report["readback"].get(k, {}).get("found") and report["readback"][k].get("content_matches") for k in ("post", "reply"))
                report["cleanup_verified"] = all(report["cleanup"].get(k, {}).get("found") is False and report["cleanup"][k].get("exhausted") for k in ("post", "reply"))
    except Exception as error:
        report["failure"] = {"type": type(error).__name__}
    finally:
        engine.dispose()
    report_path = output / ("report.json" if args.publish_test or cleanup_only else "preview-report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(report_path), **report}, ensure_ascii=False, indent=2))
    return 1 if "failure" in report else 0


if __name__ == "__main__":
    raise SystemExit(main())
