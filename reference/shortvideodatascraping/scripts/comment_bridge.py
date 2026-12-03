"""Start the persistent native-comment bridge and its authenticated HTTP service."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import httpx
from cryptography.fernet import Fernet
from scripts.build_comment_bridge import build, pairing_token, PINNED_SHA256


def process_image(pid, terminate=False, expected=None):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = kernel.OpenProcess(0x1000 | (0x100001 if terminate else 0), False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buffer, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            raise OSError('Cannot query recorded bridge image')
        image = Path(buffer.value).resolve()
        if terminate:
            allowed = {(ROOT / 'runtime/wx_channel' / name).resolve() for name in ('wx_channel_v5.7.14.exe', 'wx_channel_comments.exe')}
            if expected is None or Path(expected).resolve() not in allowed or image != Path(expected).resolve():
                raise RuntimeError('Recorded PID is not the verified official bridge')
            if not kernel.TerminateProcess(handle, 0) or kernel.WaitForSingleObject(handle, 10000) != 0:
                raise OSError('Cannot stop verified official bridge')
        return image
    finally:
        kernel.CloseHandle(handle)


def recorded_bridge(pid_file, allowed_images):
    try:
        pid = int(pid_file.read_text(encoding='ascii'))
    except (FileNotFoundError, ValueError):
        return None, None
    if not 0 < pid <= 0xFFFFFFFF:
        return None, None
    try:
        image = process_image(pid)
    except OSError as exc:
        if getattr(exc, 'winerror', None) == 87:  # OpenProcess: the recorded PID no longer exists.
            return None, None
        raise
    if image not in allowed_images:
        return None, None
    return pid, image


def credentials():
    data = ROOT / 'data'
    encryption = Fernet((data / '.secret.key').read_bytes())
    with sqlite3.connect('file:' + str(data / 'channels.db').replace('\\', '/') + '?mode=ro', uri=True) as db:
        node = db.execute('SELECT secret,lease_until FROM nodes WHERE base_url=?', ('http://127.0.0.1:2026',)).fetchone()
    if not node or not node[0]:
        raise RuntimeError('请先使用 scripts/local_bridge.py 登记本机节点')
    return encryption.decrypt(node[0].encode()).decode(), encryption, node[1]


def serve():
    import uvicorn
    from app.comment_bridge import create_app
    token, encryption, _ = credentials()
    app = create_app(token, ROOT / 'data/comment-bridge', encryption, pairing_token=pairing_token())
    uvicorn.run(app, host='127.0.0.1', port=2027, workers=1,
                access_log=False, log_level='warning', ws_max_size=32768)


def start():
    if os.name != 'nt' or not ctypes.windll.shell32.IsUserAnAdmin():
        raise RuntimeError('需要管理员权限切换微信桥接。请右键“启动视频号桥接.cmd”，选择“以管理员身份运行”。')
    if not (ROOT / 'data/.secret.key').exists() or not (ROOT / 'data/channels.db').exists():
        from scripts.local_bridge import main as register_node
        register_node()
    try:
        token, _, lease_until = credentials()
    except RuntimeError:
        from scripts.local_bridge import main as register_node
        register_node()
        token, _, lease_until = credentials()
    headers = {'X-Local-Auth': token}
    output = ROOT / 'data/comment-bridge'
    output.mkdir(parents=True, exist_ok=True)
    state_path = output / 'launcher.json'
    def state(value, **kwargs):
        state_path.write_text(json.dumps({'state': value, 'updated_at': time.time(), **kwargs}), encoding='utf-8')
    def get(path, port=2026):
        response = httpx.get(f'http://127.0.0.1:{port}' + path, headers=headers, trust_env=False, timeout=3)
        response.raise_for_status()
        return response.json()
    def spawn(command, cwd):
        with (output / 'stdout.log').open('ab') as stdout, (output / 'stderr.log').open('ab') as stderr:
            return subprocess.Popen(command, cwd=cwd, env={**os.environ, 'WX_CHANNEL_TOKEN': token, 'PYTHONIOENCODING': 'utf-8'},
                                    stdout=stdout, stderr=stderr, creationflags=subprocess.CREATE_NO_WINDOW)
    original = ROOT / 'runtime/wx_channel/wx_channel_v5.7.14.exe'
    target = original.with_name('wx_channel_comments.exe')
    pid_file = ROOT / 'data/bridge.pid'
    previous, image = recorded_bridge(pid_file, {original.resolve(), target.resolve()})
    try:
        snapshot = get('/api/channels/status')['data']
    except httpx.ConnectError:
        if previous is not None:
            raise RuntimeError('已有桥接进程，采集接口暂不可达，请检查桥接日志')
        snapshot = None
    else:
        if previous is None:
            raise RuntimeError('2026 端口已被占用，无法确认是本工程桥接')
    if lease_until > time.time() or (snapshot and any(c.get('active_requests', 0) for c in snapshot.get('client_list', []))):
        raise RuntimeError('节点正在执行业务，未切换桥接；稍后重试')
    up_to_date = False
    if image == target.resolve():
        manifest_path = target.with_suffix('.manifest.json')
        manifest = json.loads(manifest_path.read_text())
        source_hash = hashlib.sha256((ROOT / 'bridge/client_comments.js').read_text(encoding='utf-8').encode()).hexdigest()
        if manifest.get('addon_sha256') == source_hash:
            if hashlib.sha256(target.read_bytes()).hexdigest() != manifest.get('sha256'):
                raise RuntimeError('现有评论桥接校验失败，未切换进程')
            up_to_date = True
    if not up_to_date:
        staged, manifest = build(filename='wx_channel_comments_next.exe')
    if hashlib.sha256(original.read_bytes()).hexdigest() != PINNED_SHA256:
        raise RuntimeError('官方桥接校验失败')
    sidecar = None
    try:
        get('/api/channels/comment/status', port=2027)
    except httpx.ConnectError:
        sidecar = spawn([sys.executable, str(Path(__file__).resolve()), 'serve'], ROOT)
        (output / 'service.pid').write_text(str(sidecar.pid), encoding='ascii')
        for _ in range(30):
            if sidecar.poll() is not None:
                raise RuntimeError('评论服务启动失败，见 data/comment-bridge/stderr.log')
            try:
                get('/api/channels/comment/status', port=2027)
                break
            except httpx.ConnectError:
                time.sleep(.3)
        else:
            raise RuntimeError('评论服务启动超时；原桥接未变更')
    if up_to_date:
        state('running', native_pid=previous, executable_sha256=manifest['sha256'])
        print('正式评论桥接已在线。')
        return
    state('switching' if previous is not None else 'starting')
    child = None
    stopped_previous = False
    try:
        if previous is not None:
            process_image(previous, terminate=True, expected=image)
            stopped_previous = True
        staged.replace(target)
        staged.with_suffix('.manifest.json').replace(target.with_suffix('.manifest.json'))
        child = spawn([str(target), '--config', str(original.parent / 'config.yaml')], original.parent)
        for _ in range(30):
            if child.poll() is not None:
                raise RuntimeError('正式桥接进程启动失败')
            try:
                get('/api/channels/status')
                break
            except httpx.HTTPError:
                time.sleep(.5)
        else:
            raise RuntimeError('正式桥接启动超时')
        pid_file.write_text(str(child.pid), encoding='ascii')
        state('running', native_pid=child.pid, executable_sha256=manifest['sha256'])
        print('正式评论桥接已启动：采集接口 2026，原生评论接口 2027。请刷新一次微信视频号页面以加载新入口。')
    except BaseException:
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait(timeout=10)
        if stopped_previous:
            restored = spawn([str(original), '--config', str(original.parent / 'config.yaml')], original.parent)
            pid_file.write_text(str(restored.pid), encoding='ascii')
            state('original_restored', native_pid=restored.pid)
        else:
            if sidecar is not None and sidecar.poll() is None:
                sidecar.terminate()
                sidecar.wait(timeout=10)
            state('failed')
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('start', 'serve', 'build'))
    args = parser.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    try:
        if args.command == 'serve':
            serve()
        elif args.command == 'build':
            path, manifest = build()
            print(json.dumps({'executable': str(path), **manifest}, ensure_ascii=False))
        else:
            start()
    except BaseException as exc:
        (ROOT / 'data/comment-bridge').mkdir(parents=True, exist_ok=True)
        (ROOT / 'data/comment-bridge/launch-error.txt').write_text(type(exc).__name__ + ': ' + str(exc), encoding='utf-8')
        raise
