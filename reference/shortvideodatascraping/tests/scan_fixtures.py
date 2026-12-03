"""Offline platform doubles: a QR is not a successful login until phone confirmation."""
import struct
import zlib

import qrcode

from app.xhs.data import XhsError, storage_state as xhs_state
from app.douyin.data import DouyinError, storage_state as douyin_state
from app.kuaishou.data import KuaishouError, storage_state as kuaishou_state
from app.bilibili.data import cookies


class ScanBrowser:
    completed = False
    error = XhsError
    platform = "xhs"
    parse = staticmethod(xhs_state)
    cookie = "a1=scan-device; web_session=scan-private-session"

    def __init__(self, state=None, **kwargs):
        self.context = self
        self.headless = True
        self.closed = False
        self.state = state or self.parse(self.cookie)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def qr(self):
        qr = qrcode.QRCode(border=4)
        qr.add_data("https://example.invalid/offline-scan")
        qr.make(fit=True)
        matrix = qr.get_matrix()
        scale = 6
        size = len(matrix) * scale
        data = b"".join((b"\0" + bytes(0 if bit else 255 for bit in row for _ in range(scale))) * scale for row in matrix)
        def chunk(kind, content):
            return struct.pack("!I", len(content)) + kind + content + struct.pack("!I", zlib.crc32(kind + content))
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!2I5B", size, size, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(data)) + chunk(b"IEND", b"")

    async def guard(self):
        pass

    async def storage_state(self):
        return self.state if self.completed else {"cookies": [], "origins": []}

    async def identity(self):
        if not self.completed:
            raise self.error("等待手机确认", state="needs_login")
        return {"user_id": "scan-" + self.platform, "nickname": "扫码测试账号"}

    async def check(self):
        return {"identity": await self.identity(), "storage": self.state}


class DouyinScan(ScanBrowser):
    platform, error = "douyin", DouyinError
    parse = staticmethod(douyin_state)
    cookie = "sessionid=scan-private-session; ttwid=scan-device"


class KuaishouScan(ScanBrowser):
    platform, error = "kuaishou", KuaishouError
    parse = staticmethod(kuaishou_state)
    cookie = "did=scan-device; passToken=scan-private-session"


class BiliScan:
    completed = False
    scanned = False

    def __init__(self, state=None, **kwargs):
        self.saved = state or cookies("SESSDATA=scan-private-session; bili_jct=scan-csrf; DedeUserID=123")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def qr(self):
        return {"url": "https://passport.bilibili.com/offline-scan", "qrcode_key": "scan-private-poll-key"}

    async def poll(self, key):
        return {"code": 0 if self.completed else 86090 if self.scanned else 86101}

    async def check(self):
        return {"user_id": "123", "nickname": "扫码测试账号"}

    def state(self):
        return self.saved


FACTORIES = {"xhs": ScanBrowser, "douyin": DouyinScan, "kuaishou": KuaishouScan, "bilibili": BiliScan}
KWARGS = {"xhs_browser_factory": ScanBrowser, "douyin_browser_factory": DouyinScan, "kuaishou_browser_factory": KuaishouScan, "bilibili_client_factory": BiliScan}


def reset():
    for factory in FACTORIES.values():
        factory.completed = False
    BiliScan.scanned = False
