"""Read-only snapshot of why wx_channel page clients stay at 0.

Records only whitelist diagnostics: bridge readiness, process/proxy TCP hints,
and whether the bridge log shows any non-status traffic. Does not print or save
tokens, cookies, media URLs, or raw bridge payloads.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BRIDGE_DIR = ROOT / ".local" / "wx-bridge"
DEFAULT_REPORT = BRIDGE_DIR / "inject-diagnose.json"
STATUS_URL = "http://127.0.0.1:2026/api/channels/status"
SAFE_RUNTIME_KEYS = (
    "clients",
    "connected",
    "fresh_clients",
    "ready_clients",
    "search_ready_clients",
    "profile_ready_clients",
    "comment_ready_clients",
    "feed_ready_clients",
    "available_count",
    "schedulable_clients",
)
SAFE_INJECTION_KEYS = (
    "enabled",
    "target_process",
    "checked",
    "started",
    "updated_at",
)
SAFE_CERT_KEYS = ("name", "installed", "checked")
SAFE_PROXY_KEYS = ("mode", "host", "port", "address", "api_port")
# Startup banners mention WebSocket/页面/注入; those are not proof of page traffic.
STARTUP_NOISE = re.compile(
    r"(WebSocket Hub 已启动|WebSocket服务已启动|页面生命周期|请打开需要下载的视频号页面|注入引擎已就绪)"
)
PAGE_TRAFFIC_HINT = re.compile(
    r"(channels\.weixin|finder|inject script|注入脚本|page js|html|client connected|页面连接|已注入)",
    re.I,
)


class DiagnoseError(Exception):
    pass


def unwrap(value):
    for _ in range(7):
        if not isinstance(value, dict):
            raise DiagnoseError("status response is not an object")
        if isinstance(value.get("data"), dict):
            value = value["data"]
        else:
            return value
    raise DiagnoseError("status nesting too deep")


def read_token():
    path = BRIDGE_DIR / "token"
    if not path.is_file():
        raise DiagnoseError(f"missing {path}")
    token = path.read_text(encoding="utf-8").strip()
    if not token:
        raise DiagnoseError("bridge token is empty")
    return token


def fetch_status(token):
    req = Request(STATUS_URL, headers={"X-Local-Auth": token})
    try:
        with urlopen(req, timeout=5) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        raise DiagnoseError(f"status HTTP {exc.code}") from exc
    except URLError as exc:
        raise DiagnoseError(f"status unreachable: {exc.reason}") from exc
    state = unwrap(raw)
    runtime = state.get("runtime") if isinstance(state.get("runtime"), dict) else {}
    injection = runtime.get("injection") if isinstance(runtime.get("injection"), dict) else {}
    certificate = runtime.get("certificate") if isinstance(runtime.get("certificate"), dict) else {}
    proxy = runtime.get("proxy") if isinstance(runtime.get("proxy"), dict) else {}
    lifecycle = runtime.get("lifecycle") if isinstance(runtime.get("lifecycle"), dict) else {}
    return {
        "bridge": {k: state.get(k) for k in SAFE_RUNTIME_KEYS},
        "injection": {k: injection.get(k) for k in SAFE_INJECTION_KEYS},
        "certificate": {k: certificate.get(k) for k in SAFE_CERT_KEYS},
        "proxy": {k: proxy.get(k) for k in SAFE_PROXY_KEYS},
        "lifecycle_state": lifecycle.get("state"),
        "lifecycle_wechat_running": lifecycle.get("wechat_running"),
    }


def powershell_json(script):
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            script,
        ],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        check=False,
    )
    if completed.returncode != 0:
        err = (completed.stderr or completed.stdout or "").strip()
        raise DiagnoseError(f"powershell probe failed: {err[:300]}")
    text = completed.stdout.strip()
    if not text:
        return {}
    return json.loads(text)


def process_proxy_snapshot():
    script = r"""
$ErrorActionPreference = 'Stop'
$appex = @(Get-Process WeChatAppEx -ErrorAction SilentlyContinue)
$weixin = @(Get-Process Weixin, WeChat -ErrorAction SilentlyContinue)
$bridge = @(Get-Process wx_channel_v5.7.14 -ErrorAction SilentlyContinue)
$to2025 = @(Get-NetTCPConnection -RemotePort 2025 -ErrorAction SilentlyContinue)
$listen = @(Get-NetTCPConnection -LocalPort 2025,2026 -State Listen -ErrorAction SilentlyContinue)
$paths = @($appex | Select-Object -ExpandProperty Path -Unique)
$driver = Get-WmiObject Win32_SystemDriver -Filter "Name='SunnyFilter2'" -ErrorAction SilentlyContinue
$owners = @()
foreach ($c in $to2025) {
  $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
  $cmd = ''
  try {
    $cmd = (Get-CimInstance Win32_Process -Filter ("ProcessId=" + $c.OwningProcess) -ErrorAction Stop).CommandLine
  } catch {}
  $kind = 'other'
  if ($cmd -match 'network\.mojom\.NetworkService') { $kind = 'network_service' }
  elseif ($cmd -match '--type=renderer') { $kind = 'renderer' }
  elseif ($proc -and $proc.ProcessName -eq 'WeChatAppEx') { $kind = 'wechat_appex' }
  $owners += [pscustomobject]@{
    pid = $c.OwningProcess
    name = if ($proc) { $proc.ProcessName } else { 'unknown' }
    state = [string]$c.State
    kind = $kind
  }
}
[pscustomobject]@{
  wechat_appex_count = $appex.Count
  weixin_count = $weixin.Count
  bridge_process_count = $bridge.Count
  wechat_appex_path_count = $paths.Count
  tcp_to_proxy_2025 = @($to2025 | Where-Object { $_.State -ne 'TimeWait' }).Count
  tcp_to_proxy_2025_states = @($owners | ForEach-Object { $_.state + ':' + $_.name + ':' + $_.kind })
  listen_2025 = @($listen | Where-Object LocalPort -eq 2025).Count
  listen_2026 = @($listen | Where-Object LocalPort -eq 2026).Count
  sunny_filter2_state = if ($driver) { $driver.State } else { 'missing' }
} | ConvertTo-Json -Compress
"""
    return powershell_json(script)


def log_snapshot():
    path = BRIDGE_DIR / "logs" / "wx_channel.log"
    if not path.is_file():
        return {"exists": False}
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    interesting = [
        ln
        for ln in lines
        if "/api/channels/status" not in ln
        and not STARTUP_NOISE.search(ln)
        and PAGE_TRAFFIC_HINT.search(ln)
    ]
    recent = lines[-12:]
    return {
        "exists": True,
        "bytes": path.stat().st_size,
        "mtime": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
        "line_count": len(lines),
        "page_traffic_hint_lines": len(interesting),
        "recent_page_traffic_hints": interesting[-5:],
        "recent_lines_sanitized": [
            re.sub(r"(token|auth|cookie)=\S+", r"\1=***", ln, flags=re.I) for ln in recent
        ],
    }


def port_open(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def build_snapshot(token):
    status = fetch_status(token)
    procs = process_proxy_snapshot()
    log = log_snapshot()
    verdict_parts = []
    clients = int(status["bridge"].get("clients") or 0)
    tcp = int(procs.get("tcp_to_proxy_2025") or 0)
    traffic_hints = int(log.get("page_traffic_hint_lines") or 0)
    states = " ".join(procs.get("tcp_to_proxy_2025_states") or [])
    if clients > 0:
        verdict_parts.append("page_clients_present")
    elif tcp == 0 and traffic_hints == 0:
        verdict_parts.append("break_before_proxy_intercept")
    elif "CloseWait" in states and clients == 0 and traffic_hints == 0:
        verdict_parts.append("proxy_attach_seen_but_no_page_mitm")
    elif tcp > 0 and clients == 0:
        verdict_parts.append("proxy_seen_but_no_page_ws")
    else:
        verdict_parts.append("proxy_or_inject_unclear")
    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "ports": {"2025": port_open(2025), "2026": port_open(2026)},
        "status": status,
        "processes": procs,
        "log": {
            "exists": log.get("exists"),
            "bytes": log.get("bytes"),
            "mtime": log.get("mtime"),
            "line_count": log.get("line_count"),
            "page_traffic_hint_lines": log.get("page_traffic_hint_lines"),
            "recent_page_traffic_hints": log.get("recent_page_traffic_hints"),
        },
        "verdict": verdict_parts,
        "next_check": (
            "Keep the pinned bridge running, fully quit desktop WeChat, reopen it, "
            "open ONE Channels window, then rerun this script. Do not loop Ctrl+R."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch-seconds", type=int, default=0, help="optional poll window")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    token = read_token()
    first = build_snapshot(token)
    last = first
    if args.watch_seconds > 0:
        deadline = time.time() + args.watch_seconds
        while time.time() < deadline:
            time.sleep(max(0.5, args.interval))
            last = build_snapshot(token)
            if last["status"]["bridge"].get("clients"):
                break
    report = {
        "ok": True,
        "first": first,
        "last": last,
        "changed": first != last,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {
        "clients": last["status"]["bridge"].get("clients"),
        "search_ready_clients": last["status"]["bridge"].get("search_ready_clients"),
        "tcp_to_proxy_2025": last["processes"].get("tcp_to_proxy_2025"),
        "tcp_to_proxy_2025_states": last["processes"].get("tcp_to_proxy_2025_states"),
        "wechat_appex_count": last["processes"].get("wechat_appex_count"),
        "sunny_filter2_state": last["processes"].get("sunny_filter2_state"),
        "page_traffic_hint_lines": last["log"].get("page_traffic_hint_lines"),
        "verdict": last["verdict"],
        "report": str(args.report),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DiagnoseError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1) from exc
