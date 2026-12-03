"""Temporarily switch our verified local bridge to the observer COPY, then restore.

Run as administrator. It never stops or alters the native WeChat processes.
Create <run-dir>/stop to restore immediately; an automatic timeout also restores.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
import httpx
from app.db import Node
from app.security import cipher
from scripts.build_protocol_observer import PINNED_SHA256


def stop_verified(pid: int, expected: Path):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000 | 0x0001 | 0x100000, False, pid)
    if not handle:
        raise OSError(ctypes.get_last_error(), "Cannot open the recorded bridge process")
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            raise OSError("Cannot verify bridge process image")
        if Path(buffer.value).resolve() != expected.resolve():
            raise ValueError("Recorded PID does not belong to the expected bridge executable")
        if not kernel.TerminateProcess(handle, 0):
            raise OSError("Cannot stop verified bridge")
        if kernel.WaitForSingleObject(handle, 10000) != 0:
            raise TimeoutError("Verified bridge did not stop")
    finally:
        kernel.CloseHandle(handle)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--duration", type=int, default=1200)
    args = parser.parse_args()
    output = args.run_dir.resolve()
    if not output.is_relative_to((ROOT / "data/client-protocol").resolve()):
        raise ValueError("Observer run directory must be within local research data")
    output.mkdir(parents=True, exist_ok=True)
    def status(state, **extra):
        temporary = output / "state.tmp"
        temporary.write_text(json.dumps({"state": state, "updated_at": time.time(), **extra}), encoding="utf-8")
        temporary.replace(output / "state.json")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        status("administrator_required")
        return 1
    original = ROOT / "runtime/wx_channel/wx_channel_v5.7.14.exe"
    observer = original.with_name("wx_channel_protocol_probe.exe")
    manifest = json.loads(observer.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    binary = original.read_bytes()
    modified = observer.read_bytes()
    if hashlib.sha256(binary).hexdigest() != PINNED_SHA256 or hashlib.sha256(modified).hexdigest() != manifest["observer_sha256"]:
        raise ValueError("Bridge binary verification failed")
    offset, length = manifest["asset_offset"], manifest["asset_bytes"]
    if len(binary) != len(modified) or binary[:offset] != modified[:offset] or binary[offset + length:] != modified[offset + length:]:
        raise ValueError("Observer modified bytes outside its declared JavaScript asset")
    engine = create_engine("sqlite:///" + str(ROOT / "data/channels.db"))
    try:
        with Session(engine) as session:
            node = session.scalar(select(Node).where(Node.base_url == "http://127.0.0.1:2026"))
            token = cipher(ROOT / "data").decrypt(node.secret.encode()).decode()
    finally:
        engine.dispose()
    environment = {**os.environ, "WX_CHANNEL_TOKEN": token}
    headers = {"X-Local-Auth": token}
    def health():
        response = httpx.get("http://127.0.0.1:2026/api/channels/status", headers=headers, trust_env=False, timeout=2)
        response.raise_for_status()
        return response.json()["data"]
    def start(path):
        with (output / "bridge.stdout.log").open("ab") as stdout, (output / "bridge.stderr.log").open("ab") as stderr:
            child = subprocess.Popen([str(path), "--config", str(original.parent / "config.yaml")], cwd=original.parent, env=environment, stdout=stdout, stderr=stderr, creationflags=subprocess.CREATE_NO_WINDOW)
        (ROOT / "data/bridge.pid").write_text(str(child.pid), encoding="ascii")
        for _ in range(30):
            if child.poll() is not None:
                raise RuntimeError("Bridge exited during initialization")
            try:
                health()
                return child
            except httpx.HTTPError:
                time.sleep(.5)
        child.terminate()
        child.wait(timeout=10)
        raise TimeoutError("Bridge initialization timed out")
    snapshot = health()
    if any(item.get("active_requests", 0) for item in snapshot.get("client_list", [])):
        status("busy_no_change")
        return 2
    previous = int((ROOT / "data/bridge.pid").read_text(encoding="ascii"))
    child = None
    stopped = False
    try:
        status("switching")
        stop_verified(previous, original)
        stopped = True
        time.sleep(1)
        child = start(observer)
        status("observer_running", pid=child.pid)
        deadline = time.monotonic() + max(30, min(args.duration, 1800))
        while child.poll() is None and time.monotonic() < deadline and not (output / "stop").exists():
            time.sleep(1)
    except Exception as error:
        status("observer_error", error_type=type(error).__name__)
    finally:
        if stopped:
            if child is not None and child.poll() is None:
                child.terminate()
                child.wait(timeout=10)
            try:
                time.sleep(1)
                restored = start(original)
                status("original_restored", pid=restored.pid)
            except Exception as error:
                status("restore_failed", error_type=type(error).__name__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
