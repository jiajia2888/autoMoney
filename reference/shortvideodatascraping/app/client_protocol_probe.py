"""Read-only protocol research helpers; deliberately separate from task execution."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from app.security import cipher


SOURCE_URL = "https://res.wx.qq.com/t/wx_fed/finder/web/web-finder/res/js/virtual_svg-icons-register.publishCjCx5HhZH5.js"
API_NAMES = ("Init", "FinderGetCommentDetail", "FinderGetCommentList", "FinderUserPage", "FinderSearch")


def source_inventory(content: bytes) -> dict:
    source = content.decode("utf-8")
    apis = []
    for name in API_NAMES:
        # Match only API declarations, excluding routes and post({name: ...}).
        match = re.search(
            r'\{name:"' + re.escape(name)
            + r'",(?:url:"[^"]+",cmdid:\d+,)?(?:scope:"(?P<scope>[^"]+)",)?'
            + r'pc:\{url:"(?P<url>[^"]+)",cmdid:(?P<cmdid>\d+)', source
        )
        if not match:
            raise ValueError(f"Source changed: declaration missing for {name}")
        apis.append({"name": name, "pc_url": match["url"], "pc_cmdid": int(match["cmdid"]), "explicit_scope": match["scope"]})
    start = source.index("class ExtTransferService{")
    end = source.index("__decorateClass([retry()],ExtTransferService.prototype", start)
    transfer = source[start:end]
    checks = {
        "native_transfer": 'invoke("finderH5ExtTransfer",n,' in transfer,
        "native_auth": 'invoke("finderH5Auth",o,' in transfer,
        "auth_conditional_on_client_auth": "needLogin=computed(()=>!envSupport.value.CLIENT_AUTH)" in transfer,
        "session_timeout_reauth": "MM_ERR_SESSIONTIMEOUT" in transfer and "await this.auth()" in transfer,
        "wrong_session_key_reauth": "MM_ERR_WRONG_SESSION_KEY" in transfer,
        "snake_case_request": "n=jsonToUnderline(n)" in transfer,
    }
    if not all(checks.values()):
        raise ValueError("Source changed: expected transport markers missing")
    return {"url": SOURCE_URL, "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content), "apis": apis, "markers": checks}


def field_shapes(value, depth=0):
    """Never return payload values, including identifiers, comment text or tokens."""
    if depth > 8:
        return "depth_limit"
    if isinstance(value, dict):
        return {str(k): field_shapes(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return {"type": "array", "length": len(value)}
    if isinstance(value, str):
        return {"type": "string", "length": len(value)}
    if value is None:
        return {"type": "null"}
    return {"type": "boolean" if isinstance(value, bool) else "number"}


def checked_navigation_url(value: str) -> str:
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname != "channels.weixin.qq.com"
            or parsed.username or parsed.password or parsed.port not in (None, 443)
            or parsed.path not in ("/web/pages/home", "/web/pages/feed", "/web/pages/profile", "/web/pages/account/like")):
        raise ValueError("Navigation replay requires a known Channels page on the official HTTPS host")
    return value


def save_encrypted(directory: Path, name: str, value, data_dir: Path):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_bytes(cipher(data_dir).encrypt(json.dumps(value, ensure_ascii=False).encode("utf-8")))


def numeric_code(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None
