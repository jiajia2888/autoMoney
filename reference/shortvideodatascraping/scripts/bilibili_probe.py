"""Small live read-only probe; saves public metadata and no login credentials."""
import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.bilibili.client import Client
from app.bilibili.data import BiliError


async def probe(args):
    report = {"tested_at": datetime.now(timezone.utc).isoformat(), "authenticated": False, "checks": {}}
    async with Client(interval=3) as client:
        calls = [("detail", lambda: client.detail(args.video)), ("keyword", lambda: client.discover("keyword", args.keyword, 1)), ("creator", lambda: client.discover("creator", args.uid, 1)), ("qr_generate", client.qr)]
        for name, call in calls:
            try:
                result = await call()
                if name == "detail":
                    video = result["video"]
                    data = {"id": video.get("bvid"), "title": video.get("title"), "description": video.get("desc"), "parts": len(video.get("pages") or [])}
                elif name == "qr_generate":
                    data = {"has_url": bool(result.get("url")), "has_poll_key": bool(result.get("qrcode_key"))}
                else:
                    data = {"ids": result["ids"], "end": result["end"]}
                report["checks"][name] = {"ok": True, **data}
            except (BiliError, ValueError) as error:
                report["checks"][name] = {"ok": False, "error": str(error)}
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v["ok"] for k, v in report["checks"].items()}))
    print(path.resolve())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", default="https://www.bilibili.com/video/BV1xx411c7mD")
    parser.add_argument("--keyword", default="科技")
    parser.add_argument("--uid", default="2")
    parser.add_argument("--output", default="test-results/bilibili/live-probe.json")
    asyncio.run(probe(parser.parse_args()))
