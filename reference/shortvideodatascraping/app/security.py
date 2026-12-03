from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit
from cryptography.fernet import Fernet


def cipher(data_dir: Path, *, use_environment=True):
    configured = os.getenv("CHANNELS_SECRET_KEY") if use_environment else None
    if configured:
        return Fernet(configured.encode())
    data_dir.mkdir(parents=True, exist_ok=True)
    key_path = data_dir / ".secret.key"
    try:
        with key_path.open("xb") as handle:
            handle.write(Fernet.generate_key())
    except FileExistsError:
        pass
    return Fernet(key_path.read_bytes())


def node_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/"):
        raise ValueError("节点地址应为 http(s)://主机:端口，不含路径、凭据或查询参数")
    try:
        parts.port
    except ValueError as error:
        raise ValueError("节点端口无效") from error
    return value.strip().rstrip("/")


def share_url(value: str) -> str:
    import re
    found = re.search(r"https://(?:weixin\.qq\.com/sph/|channels\.weixin\.qq\.com/)[^\s<>\"'，。]+", value)
    if not found:
        raise ValueError("请输入视频号分享链接（https://weixin.qq.com/sph/...）")
    url = found.group(0)
    parsed = urlsplit(url)
    if parsed.hostname not in ("weixin.qq.com", "channels.weixin.qq.com") or parsed.username or parsed.port:
        raise ValueError("视频号链接无效")
    return url

