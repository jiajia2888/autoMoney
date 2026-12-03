"""Read-only platform QR availability probe. No login and no user browser profiles."""
import asyncio
from importlib import import_module
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


async def probe(platform):
    started = time.monotonic()
    if platform == "bilibili":
        from app.bilibili.client import Client
        try:
            async with Client() as client:
                result = await asyncio.wait_for(client.qr(), timeout=25)
                assert result.get("url") and result.get("qrcode_key")
                return {"platform": platform, "qr_available": True}
        except Exception as error:
            return {"platform":platform,"qr_available":False,"reason":str(error)[:200]}
    module = import_module("app." + platform + ".browser")
    chrome = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
    if chrome.is_file():
        os.environ[platform.upper() + "_BROWSER_EXECUTABLE"] = str(chrome)
    try:
        from app.scan_browser import headless_login
        async with module.Browser(headless=headless_login(platform)) as browser:
            data = await asyncio.wait_for(browser.qr(), timeout=55)
            assert data and data.startswith(b"\x89PNG")
            return {"platform":platform,"qr_available":True,"seconds":round(time.monotonic()-started,1)}
    except Exception as error:
        return {"platform":platform,"qr_available":False,"reason":str(error)[:200],"seconds":round(time.monotonic()-started,1)}


async def main():
    results = await asyncio.gather(*(probe(platform) for platform in ("xhs","douyin","kuaishou","bilibili")))
    output = Path("test-results/qr-live")
    output.mkdir(parents=True, exist_ok=True)
    (output/"availability.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(results,ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
