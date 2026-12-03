"""Isolated, read-only feasibility probe for YiQiLiang's two web login flows.

This does not register a collection node or declare any collection capability.
Only fixed login/profile/search/list endpoints are callable here.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import httpx

from app.security import cipher

ORIGIN = "https://channels.weixin.qq.com"
PROMOTE = "/promote/api/web/"
ASSISTANT = "/cgi-bin/mmfinderassistant-bin/"
LOGIN_PAGE = ORIGIN + "/promote/pages/platform/login-iframe"
CREATE_PAGE = ORIGIN + "/promote/pages/platform/create-order"
HOME_PAGE = ORIGIN + "/promote/pages/platform/home"
FLOWS = {
    "promote": {
        "token": PROMOTE + "auth/auth_login_token",
        "status": PROMOTE + "auth/auth_login_status",
        "qr": ORIGIN + "/promote/pages/mobile_login?token=",
    },
    "assistant": {
        "token": ASSISTANT + "auth/auth_login_code",
        "status": ASSISTANT + "auth/auth_login_status",
        "qr": ORIGIN + "/mobile/confirm_login.html?token=",
    },
}


class LoginProbeError(Exception):
    """Messages intentionally exclude upstream bodies, URLs and credentials."""


def profile_identity(kind, payload):
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return None
    account = data.get("selfAccountInfo" if kind == "promote" else "finderUser")
    if not isinstance(account, dict):
        return None
    finder_id = account.get("username" if kind == "promote" else "finderUsername")
    return finder_id if isinstance(finder_id, str) and finder_id.strip() and len(finder_id) <= 255 else None


def external_export_id(data_dir: Path):
    """Use an actual web exportId from this probe's own earlier public results."""
    folder = data_dir / "web-login-probe"
    for path in sorted(folder.glob("promote-*.responses.enc"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            raw = json.loads(cipher(data_dir).decrypt(path.read_bytes()))
            objects = raw.get("author_videos", {}).get("data", {}).get("objects", [])
            for obj in objects:
                value = obj.get("exportId")
                if isinstance(value, str) and value:
                    return value
        except Exception:
            # A broken old result must not be interpreted as a target video.
            continue
    return ""


def inspect_payload(payload, http_status=200):
    """Report structure and error codes, without echoing upstream strings."""
    if not isinstance(payload, dict):
        return {"http": http_status, "accepted": False, "format": "unexpected"}
    codes = {}
    current = payload
    for depth in range(5):
        for key in ("errCode", "errcode", "ret", "Ret", "code"):
            value = current.get(key)
            if isinstance(value, (int, float)) or value in ("0", "200"):
                codes[f"{depth}.{key}"] = value
            elif key in current:
                codes[f"{depth}.{key}"] = "nonzero_or_unexpected"
        for key in ("baseResp", "baseResponse", "BaseResponse"):
            base = current.get(key)
            if isinstance(base, dict):
                for name in ("ret", "Ret", "errCode", "errcode"):
                    if name in base:
                        value = base[name]
                        codes[f"{depth}.{key}.{name}"] = value if isinstance(value, int) else (0 if value == "0" else "nonzero_or_unexpected")
        if not isinstance(current.get("data"), dict):
            break
        current = current["data"]
    failed = bool(payload.get("error")) or any(str(value) != "0" for value in codes.values())
    lists = {}
    def visit(value, path="", depth=0):
        if depth > 5:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                # Field names come from fixed API responses, never field values.
                if key in ("token", "cookie", "session", "sessionid"):
                    continue
                visit(item, f"{path}.{key}".lstrip("."), depth + 1)
        elif isinstance(value, list):
            lists[path] = {"count": len(value), "first_fields": sorted(value[0])[:35] if value and isinstance(value[0], dict) else []}
    visit(payload)
    return {
        "http": http_status, "accepted": 200 <= http_status < 300 and not failed,
        "codes": codes, "top_fields": sorted(payload),
        "data_fields": sorted(payload["data"]) if isinstance(payload.get("data"), dict) else [],
        "lists": lists,
    }


class WebLoginProbe:
    def __init__(self, kind, *, transport=None):
        if kind not in FLOWS:
            raise ValueError("unknown login kind")
        self.kind = kind
        self.flow = FLOWS[kind]
        self.client = httpx.Client(
            base_url=ORIGIN, timeout=15, trust_env=False, follow_redirects=False,
            transport=transport,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"},
        )
        self.challenge = None
        self.finder_id = ""

    def close(self):
        self.client.close()

    def post(self, path, body, page=None, params=None, form=False):
        query = dict(params or {})
        if page:
            query["_pageUrl"] = page
        try:
            # Preserve YiQiLiang's form encoding for its _data endpoints.
            values = {key: list(value) if isinstance(value, dict) else value for key, value in body.items()}
            response = self.client.post(path, params=query, **({"data": values} if form else {"json": body}))
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            raise LoginProbeError("请求微信接口失败，请检查网络后重试") from None
        return payload, inspect_payload(payload, response.status_code)

    def create(self):
        payload, summary = self.post(self.flow["token"], {}, LOGIN_PAGE if self.kind == "promote" else None)
        data = payload.get("data") if isinstance(payload, dict) else None
        if not summary["accepted"] or not isinstance(data, dict) or not isinstance(data.get("token"), str) or not data["token"]:
            raise LoginProbeError("未取得有效的扫码登录凭据")
        self.challenge = data
        return self.flow["qr"] + data["token"]

    def poll(self):
        if not self.challenge:
            raise LoginProbeError("请先生成二维码")
        params = {"token": self.challenge["token"]} if self.kind == "assistant" else None
        payload, summary = self.post(self.flow["status"], self.challenge, LOGIN_PAGE if self.kind == "promote" else None, params)
        data = payload.get("data") if isinstance(payload, dict) else None
        if not summary["accepted"] or not isinstance(data, dict):
            raise LoginProbeError("扫码状态查询失败")
        status = data.get("status")
        if status == 1 and data.get("acctStatus") == 1:
            expected = "promotewebsessionid" if self.kind == "promote" else "sessionid"
            cookies = self.export_cookies()
            # Assistant can return several cookie names; require actual Set-Cookie,
            # then auth_data must validate the identity before the session is saved.
            if not cookies or (self.kind == "promote" and not any(x["name"] == expected for x in cookies)):
                raise LoginProbeError("扫码已确认，但未取得对应网站的登录 Cookie")
            return "CONFIRMED"
        if status == 5 and data.get("acctStatus") == 1:
            return "SCANNED"
        if status == 4:
            return "EXPIRED"
        if status == 0:
            return "POLLING"
        raise LoginProbeError("微信返回了未支持的登录状态")

    def export_cookies(self):
        return [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path,
                 "secure": c.secure, "expires": c.expires}
                for c in self.client.cookies.jar if c.domain.lstrip(".") == "channels.weixin.qq.com"]

    def profile(self):
        path = PROMOTE + "transfer/MMFinderPromotionLiveDspApiSvr/getLivePromotionUserProfile" if self.kind == "promote" else ASSISTANT + "auth/auth_data"
        payload, summary = self.post(path, {}, HOME_PAGE if self.kind == "promote" else None)
        if summary["accepted"]:
            self.finder_id = profile_identity(self.kind, payload) or ""
        return payload, summary

    def save(self, data_dir: Path, identity_payload):
        key = uuid.uuid4().hex
        output = data_dir / "web-login-probe" / f"{self.kind}-{key}.enc"
        output.parent.mkdir(parents=True, exist_ok=True)
        document = {"version": 1, "kind": self.kind, "saved_at": time.time(), "cookies": self.export_cookies(), "identity": identity_payload}
        output.write_bytes(cipher(data_dir).encrypt(json.dumps(document, ensure_ascii=False).encode()))
        return output

    def probe(self, *, keyword, author, video_id):
        """One page per fixed endpoint. An accepted response is not proof of completeness."""
        timestamp = int(time.time())
        if self.kind == "promote":
            calls = [
                ("author_search", PROMOTE + "transfer/MmFinderPromotionApiSvr/searchAccount", {"query": keyword, "flag": 1, "currentPage": 1, "pageSize": 5, "baseReq": {"featureFlag": 26}}),
                ("author_videos", PROMOTE + "transfer/MmFinderPromotionApiSvr/getFinderObject", {"startTs": str(timestamp - 90 * 86400), "endTs": str(timestamp), "encryptedUsername": author, "limit": 5, "baseReq": {"featureFlag": 26}}),
                ("keyword_videos_scope_unverified", PROMOTE + "transfer/MMFinderPromotionLiveDspApiSvr/searchFinderObject", {"query": keyword, "targetUsername": "", "limit": 5, "offset": 0}),
            ]
        else:
            base = {"timestamp": str(timestamp * 1000), "_log_finder_id": self.finder_id, "_log_finder_uin": "", "rawKeyBuff": None, "pluginSessionId": None, "scene": 7, "reqScene": 7}
            calls = [
                ("own_videos", ASSISTANT + "post/post_list", {**base, "pageSize": 5, "currentPage": 1}),
            ]
            if video_id:
                calls.append(("external_video_comments_scope_unverified", ASSISTANT + "comment/comment_list", {**base, "exportId": video_id, "commentSelection": 0, "lastBuff": "", "forMcn": False}))
        report = {}
        raw = {}
        if self.kind == "assistant" and not video_id:
            report["external_video_comments_scope_unverified"] = {"accepted": False, "skipped": "missing_web_export_id"}
        for name, path, body in calls:
            try:
                payload, summary = self.post(path, body, CREATE_PAGE if self.kind == "promote" else None, form=self.kind == "promote")
                report[name] = summary
                raw[name] = payload
            except LoginProbeError:
                report[name] = {"accepted": False, "network_or_format_error": True}
            time.sleep(1)
        return report, raw
