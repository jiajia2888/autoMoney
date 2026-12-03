import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from scripts import comment_bridge


@pytest.mark.parametrize('pid_state', ['missing', 'exited', 'reused'])
def test_start_offline_bridge_with_no_live_recorded_process(tmp_path, monkeypatch, pid_state):
    data = tmp_path / 'data'
    data.mkdir()
    (data / '.secret.key').touch()
    (data / 'channels.db').touch()
    pid_file = data / 'bridge.pid'
    if pid_state != 'missing':
        pid_file.write_text('42')
    runtime = tmp_path / 'runtime/wx_channel'
    runtime.mkdir(parents=True)
    original = runtime / 'wx_channel_v5.7.14.exe'
    original.write_bytes(b'fixture original')
    monkeypatch.setattr(comment_bridge, 'ROOT', tmp_path)
    monkeypatch.setattr(comment_bridge, 'PINNED_SHA256', hashlib.sha256(original.read_bytes()).hexdigest())
    monkeypatch.setattr(comment_bridge, 'credentials', lambda: ('fixture-token', None, 0))
    monkeypatch.setattr(comment_bridge.ctypes, 'windll', SimpleNamespace(shell32=SimpleNamespace(IsUserAnAdmin=lambda: True)), raising=False)
    launched = []

    def image(pid, terminate=False, expected=None):
        assert pid == 42 and not terminate
        if pid_state == 'exited':
            error = OSError('Process exited')
            error.winerror = 87
            raise error
        return tmp_path / 'unrelated.exe'

    def build(filename):
        staged = runtime / filename
        staged.write_bytes(b'fixture bridge')
        staged.with_suffix('.manifest.json').write_text('{}')
        return staged, {'sha256': 'fixture-bridge-hash'}

    def get(url, **kwargs):
        needs = 'serve' if ':2027/' in url else 'wx_channel_comments.exe'
        if needs not in launched:
            raise httpx.ConnectError('Connection refused')
        return httpx.Response(200, json={'data': {}}, request=httpx.Request('GET', url))

    def spawn(command, **kwargs):
        launched.append('serve' if command[-1] == 'serve' else Path(command[0]).name)
        return SimpleNamespace(pid=100 + len(launched), poll=lambda: None)

    monkeypatch.setattr(comment_bridge, 'process_image', image)
    monkeypatch.setattr(comment_bridge, 'build', build)
    monkeypatch.setattr(comment_bridge.httpx, 'get', get)
    monkeypatch.setattr(comment_bridge.subprocess, 'Popen', spawn)
    comment_bridge.start()

    assert launched == ['serve', 'wx_channel_comments.exe']
    assert pid_file.read_text() == '102'
    state = json.loads((data / 'comment-bridge/launcher.json').read_text())
    assert state['state'] == 'running' and state['native_pid'] == 102
