"""Distribute the client-side login helper, bound to the requesting workbench."""
from __future__ import annotations

import io
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
import zipfile

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles


SOURCE = Path(__file__).resolve().parents[1] / "extensions" / "cookie-helper"
GUIDE = Path(__file__).parent / "web" / "extension-guide"
FILES = ("manifest.json", "background.js", "bridge.js", "platforms.js", "popup.html", "popup.js", "popup.css", "icon.png", "README.txt")


def origin_for(request):
    parsed = urlsplit(str(request.url))
    try:
        port = parsed.port
        host = parsed.hostname
        if parsed.scheme not in ("http", "https") or not host or not re.fullmatch(r"[a-zA-Z0-9.:_-]+", host) or parsed.username or parsed.password:
            raise ValueError("Invalid origin")
    except ValueError:
        raise HTTPException(400, "工作台访问地址无效") from None
    host = f"[{host}]" if ":" in host else host
    suffix = f":{port}" if port and port != (443 if parsed.scheme == "https" else 80) else ""
    return f"{parsed.scheme}://{host}{suffix}"


def package(origin):
    parsed = urlsplit(origin)
    host = f"[{parsed.hostname}]" if ":" in parsed.hostname else parsed.hostname
    pattern = f"{parsed.scheme}://{host}/*"
    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    manifest["content_scripts"][0]["matches"] = [pattern]
    manifest["host_permissions"].append(pattern)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            value = json.dumps(manifest, ensure_ascii=False, indent=2).encode() if name == "manifest.json" else (SOURCE / name).read_bytes()
            archive.writestr("jiliu-cookie-helper/" + name, value)
        config = "self.JILIU_CONFIG = " + json.dumps({"origins": [origin]}, ensure_ascii=False) + ";\n"
        archive.writestr("jiliu-cookie-helper/config.js", config)
    return output.getvalue()


def install(app):
    @app.get("/browser-extension/", include_in_schema=False)
    def guide():
        return FileResponse(GUIDE / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/browser-extension/info", include_in_schema=False)
    def info(request: Request):
        manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
        return {"version": manifest["version"], "protocol": 1, "origin": origin_for(request), "platforms": ["xhs", "douyin", "kuaishou", "bilibili"]}

    @app.get("/browser-extension/download", include_in_schema=False)
    def download(request: Request):
        return Response(package(origin_for(request)), media_type="application/zip", headers={
            "Content-Disposition": 'attachment; filename="jiliu-cookie-helper.zip"', "Cache-Control": "no-store"})

    @app.get("/browser-extension/install.cmd", include_in_schema=False)
    def installer(request: Request):
        template = (SOURCE.parent / "install-template.cmd").read_text(encoding="utf-8")
        helper = (SOURCE.parent / "install-helper.ps1").read_text(encoding="utf-8")
        browser = request.query_params.get("browser", "auto")
        if browser not in ("auto", "edge", "chrome"):
            raise HTTPException(400, "请选择 Chrome 或 Edge")
        if browser == "auto":
            agent = request.headers.get("user-agent", "")
            browser = "edge" if "Edg/" in agent else "chrome" if "Chrome/" in agent else "auto"
        # PowerShell string literal; the request Host is also checked by TrustedHostMiddleware.
        origin = origin_for(request).replace("'", "''")
        helper = helper.replace("__DOWNLOAD_URL__", origin + "/browser-extension/download").replace("__WORKBENCH_URL__", origin).replace("__BROWSER__", browser)
        return Response(template.replace("__HELPER_SCRIPT__", helper).replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"),
                        media_type="application/octet-stream", headers={
                            "Content-Disposition": f'attachment; filename="jiliu-extension-setup-{browser}.cmd"', "Cache-Control": "no-store"})

    app.mount("/browser-extension/assets", StaticFiles(directory=GUIDE), name="extension-guide")
