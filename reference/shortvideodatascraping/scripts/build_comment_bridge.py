"""Build a persistent comment-enabled COPY of the pinned upstream executable.

Only the embedded API JavaScript resource changes. No native WeChat file changes.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import secrets
import sys
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PINNED_SHA256 = '39c9e27b29a48eef5ead2f0f016772b9e3149c2eff7affc4aac1734ef3e27e6d'
ASSET_OFFSET = 22173408
ASSET_BYTES = 42876
ASSET_SHA256 = 'ffdf4cc3e86be6a11fbe88ab76d375d1dc894196e7a7a812e722d29b0e5ff8d9'


def extend_asset(original: bytes, addon: str) -> bytes:
    source = original.decode('utf-8')
    if '`' in source or re.search(r'\\\r?\n', source):
        raise ValueError('Unexpected upstream string syntax')
    if source.count('window.__wx_api_client = {') != 1:
        raise ValueError('Upstream API resource changed')
    def compact(value):
        value = re.sub(r'(?m)^[ \t]*//[^\n]*(?:\n|$)', '\n', value)
        return re.sub(r'(?m)^[ \t]+', '', value)
    result = (compact(addon) + '\n' + compact(source)).encode('utf-8')
    if len(result) > len(original):
        raise ValueError('Comment addon exceeds embedded resource capacity')
    return result + b' ' * (len(original) - len(result))


def pairing_token(root=ROOT):
    encryption = Fernet((root / 'data/.secret.key').read_bytes())
    path = root / 'data/comment-bridge/pairing.enc'
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encryption.encrypt(secrets.token_urlsafe(32).encode()))
    return encryption.decrypt(path.read_bytes()).decode()


def build(root=ROOT, filename='wx_channel_comments.exe'):
    source = root / 'runtime/wx_channel/wx_channel_v5.7.14.exe'
    binary = source.read_bytes()
    if hashlib.sha256(binary).hexdigest() != PINNED_SHA256:
        raise ValueError('Upstream executable checksum mismatch')
    asset = binary[ASSET_OFFSET:ASSET_OFFSET + ASSET_BYTES]
    if hashlib.sha256(asset).hexdigest() != ASSET_SHA256:
        raise ValueError('Pinned upstream API resource checksum mismatch')
    addon = (root / 'bridge/client_comments.js').read_text(encoding='utf-8')
    if addon.count('__COMMENT_BRIDGE_PAIRING__') != 1:
        raise ValueError('Pairing placeholder changed')
    configured = addon.replace('__COMMENT_BRIDGE_PAIRING__', json.dumps(pairing_token(root)))
    replacement = extend_asset(asset, configured)
    offset = ASSET_OFFSET
    output = binary[:offset] + replacement + binary[offset + len(asset):]
    if filename not in ('wx_channel_comments.exe', 'wx_channel_comments_next.exe'):
        raise ValueError('Unexpected comment bridge output filename')
    target = source.with_name(filename)
    target.write_bytes(output)
    manifest = {'kind': 'persistent-comment-bridge', 'version': 1,
                'source_sha256': PINNED_SHA256, 'sha256': hashlib.sha256(output).hexdigest(),
                'asset_offset': offset, 'asset_bytes': len(asset),
                'addon_sha256': hashlib.sha256(addon.encode()).hexdigest(),
                'only_embedded_asset_changed': True, 'native_wechat_binaries_modified': False}
    target.with_suffix('.manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return target, manifest


if __name__ == '__main__':
    path, manifest = build()
    print(json.dumps({'executable': str(path), **manifest}, ensure_ascii=False, indent=2))
