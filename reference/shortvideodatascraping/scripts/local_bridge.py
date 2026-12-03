"""Start a checksum-pinned local wx_channel and register its encrypted node token.

Download the executable from its official release page first. Starting upstream
may install its proxy root certificate; see README before running this command.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import ctypes
import logging

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from sqlalchemy import select
from app.db import Node, database
from app.security import cipher
from app.worker import uid

VERSION = "v5.7.14"
SHA256 = "39c9e27b29a48eef5ead2f0f016772b9e3149c2eff7affc4aac1734ef3e27e6d"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    (root / "data").mkdir(exist_ok=True)
    logging.basicConfig(filename=root / "data" / "bridge.launch.log", encoding="utf-8", level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.info("Bridge launcher started; administrator=%s", bool(ctypes.windll.shell32.IsUserAnAdmin()) if os.name == "nt" else "n/a")
    executable = root / "runtime" / "wx_channel" / f"wx_channel_{VERSION}.exe"
    if not executable.is_file():
        raise SystemExit(f"请从官方发布页下载 {executable.name} 到 {executable.parent}；见 README。")
    if hashlib.sha256(executable.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("桥接文件校验不匹配，未启动。请重新核对官方发布文件。")
    directory = Path(os.getenv("CHANNELS_DATA_DIR", "data")).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    encryption = cipher(directory)
    engine, factory = database(os.getenv("DATABASE_URL") or f"sqlite:///{directory / 'channels.db'}")
    try:
        with factory.begin() as session:
            node = session.scalar(select(Node).where(Node.base_url == "http://127.0.0.1:2026"))
            if not node:
                token = secrets.token_urlsafe(32)
                node = Node(id=uid(), name="本机视频号", account_label="本机微信会话", base_url="http://127.0.0.1:2026", secret=encryption.encrypt(token.encode()).decode())
                session.add(node)
            else:
                token = encryption.decrypt(node.secret.encode()).decode() if node.secret else ""
        headers = {"X-Local-Auth": token} if token else {}
        try:
            existing = httpx.get("http://127.0.0.1:2026/api/channels/status", headers=headers, timeout=2, trust_env=False)
        except httpx.HTTPError:
            existing = None
        if existing is not None:
            if existing.status_code == 200:
                print("本机桥接服务已在线，请在账号池检测连接。")
                return
            raise SystemExit("2026 端口已有服务但授权不匹配，未重复启动；请核对现有节点令牌。")
        if os.name == "nt" and not ctypes.windll.shell32.IsUserAnAdmin():
            raise SystemExit("微信进程注入需要管理员权限。请右键工程目录的“启动视频号桥接.cmd”，选择“以管理员身份运行”。")
        environment = {**os.environ, "WX_CHANNEL_TOKEN": token}
        logging.info("Starting verified upstream executable")
        print("正在启动官方桥接程序；上游可能安装本地代理根证书。", flush=True)
        with (directory / "bridge.stdout.log").open("ab") as stdout, (directory / "bridge.stderr.log").open("ab") as stderr:
            process = subprocess.Popen([str(executable), "--config", str(executable.parent / "config.yaml")], cwd=executable.parent, env=environment, stdout=stdout, stderr=stderr,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        (directory / "bridge.pid").write_text(str(process.pid), encoding="ascii")
        logging.info("Upstream PID %s", process.pid)
        for _ in range(20):
            if process.poll() is not None:
                raise SystemExit("桥接进程已退出，请查看 data/bridge.stderr.log 和 bridge.stdout.log。")
            try:
                response = httpx.get("http://127.0.0.1:2026/api/channels/status", headers=headers, timeout=1, trust_env=False)
                if response.status_code == 200:
                    print(f"桥接已启动（PID {process.pid}），账号节点已登记；请打开视频号并在工作台检测连接。")
                    return
            except httpx.HTTPError:
                pass
            time.sleep(.5)
        print("桥接仍在初始化；可在账号池检测连接，日志保存在 data/bridge.*.log。")
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        logging.error("Launcher exited: %s: %s", type(exc).__name__, exc)
        raise
