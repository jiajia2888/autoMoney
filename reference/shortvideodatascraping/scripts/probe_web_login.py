"""Run: python scripts/probe_web_login.py --kind promote (or assistant)."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.security import cipher
from app.web_login_probe import WebLoginProbe, LoginProbeError, profile_identity, external_export_id


def main():
    parser = argparse.ArgumentParser(description="易起量网页登录态复用验证（独立工具）")
    parser.add_argument("--kind", choices=("promote", "assistant"), default="promote")
    parser.add_argument("--keyword", default="风景")
    parser.add_argument("--author", default="v2_060000231003b20faec8c6eb8819c7ddce04eb3cb0779c2a08b7a3fa9714382680a2a8bde8c7@finder")
    parser.add_argument("--video-id", default="", help="网页接口的 exportId；未指定时使用此前投手验证结果中的真实 exportId")
    parser.add_argument("--wait", type=int, default=180)
    args = parser.parse_args()
    output = ROOT / "data" / "web-login-probe"
    output.mkdir(parents=True, exist_ok=True)
    probe = WebLoginProbe(args.kind)
    try:
        import qrcode
        from qrcode.image.pure import PyPNGImage
        url = probe.create()
        qr_path = output / f"{args.kind}-qr.png"
        qrcode.make(url, image_factory=PyPNGImage, border=4).save(str(qr_path))
        print(json.dumps({"state": "QR_READY", "kind": args.kind, "qr_file": str(qr_path)}, ensure_ascii=False), flush=True)
        previous = None
        deadline = time.monotonic() + max(1, min(args.wait, 300))
        while time.monotonic() < deadline:
            state = probe.poll()
            if state != previous:
                print(json.dumps({"state": state}, ensure_ascii=False), flush=True)
                previous = state
            if state == "EXPIRED":
                return 2
            if state == "CONFIRMED":
                break
            time.sleep(2)
        else:
            print(json.dumps({"state": "EXPIRED", "message": "扫码等待超时，请重新运行工具生成二维码"}, ensure_ascii=False), flush=True)
            return 2
        identity, summary = probe.profile()
        # A login without a usable identity cannot be admitted to an account pool.
        finder_id = profile_identity(args.kind, identity)
        if not summary["accepted"] or not finder_id:
            print(json.dumps({"state": "IDENTITY_UNVERIFIED", "profile": summary}, ensure_ascii=False), flush=True)
            return 3
        session_path = probe.save(ROOT / "data", identity)
        print(json.dumps({"state": "SESSION_SAVED", "kind": args.kind, "finder_id": finder_id, "cookie_names": [c["name"] for c in probe.export_cookies()], "encrypted_session": str(session_path)}, ensure_ascii=False), flush=True)
        report, raw = probe.probe(keyword=args.keyword, author=args.author, video_id=args.video_id or external_export_id(ROOT / "data"))
        report_path = session_path.with_suffix(".report.json")
        report_path.write_text(json.dumps({"kind": args.kind, "recorded_at": time.time(), "tests": report, "note": "仅单页可行性验证；accepted 不代表返回目标数据或全量采集"}, ensure_ascii=False, indent=2), encoding="utf-8")
        session_path.with_suffix(".responses.enc").write_bytes(cipher(ROOT / "data").encrypt(json.dumps(raw, ensure_ascii=False).encode()))
        print(json.dumps({"state": "PROBE_FINISHED", "report": str(report_path), "tests": report}, ensure_ascii=False), flush=True)
        return 0
    except LoginProbeError as error:
        print(json.dumps({"state": "FAILED", "message": str(error)}, ensure_ascii=False), flush=True)
        return 1
    finally:
        probe.close()


if __name__ == "__main__":
    raise SystemExit(main())
