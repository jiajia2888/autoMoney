"""HTTP adapter for nobiyou/wx_channel v5.7.14; no platform protocol is copied."""
from __future__ import annotations

import httpx
import hashlib
from pathlib import Path


class BridgeError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


def layers(value):
    """Only unwrap known envelopes, never recursively search unrelated objects."""
    for _ in range(6):
        if not isinstance(value, dict):
            raise BridgeError("节点响应格式不符合预期", False)
        yield value
        if not isinstance(value.get("data"), dict):
            return
        value = value["data"]


def unwrap(value):
    result = value
    for item in layers(value):
        result = item
        if item.get("success") is False:
            raise BridgeError("节点操作未成功，请检查节点运行状态")
        for name in ("code", "errCode", "errcode"):
            if name in item and str(item[name]) not in ("0", "None"):
                # Upstream messages can contain query strings and session material.
                raise BridgeError(f"节点或平台返回错误（{name}={item[name]}），请检查节点状态与当前视频页面")
        base = item.get("BaseResponse") or item.get("baseResponse")
        if isinstance(base, dict) and str(base.get("Ret", base.get("ret", 0))) != "0":
            raise BridgeError("平台拒绝请求，请在微信客户端检查登录和页面状态")
    return result


def page(value, keys):
    value = unwrap(value)
    for key in keys:
        if key in value:
            items = value[key]
            if not isinstance(items, list):
                raise BridgeError(f"节点列表字段 {key} 格式变化", False)
            return items, str(value.get("lastBuffer") or value.get("nextMarker") or "")
    raise BridgeError("节点响应缺少列表字段，请检查上游版本兼容性", False)


def video_detail(value):
    value = unwrap(value)
    obj = value.get("object") or value.get("feed") or value
    if isinstance(obj, list):
        obj = obj[0] if obj else {}
    if not isinstance(obj, dict) or not obj.get("id"):
        raise BridgeError("未获取到有效视频详情，请在微信中打开目标视频后重试")
    return obj


def readiness(value):
    state = unwrap(value)
    fresh = [x for x in state.get("client_list", []) if x.get("fresh")]
    if len(fresh) > 1:
        return "multiple_sessions", {}, "检测到多个在线页面；请每个节点只连接一个微信会话"
    caps = {kind: int(state.get(f"{kind}_ready_clients") or 0) > 0 for kind in ("search", "feed", "profile", "comment")}
    if any(caps.values()):
        return "ready", caps, ""
    return "waiting_client", caps, "桥接服务在线；请打开微信视频号页面并等待连接"


class Bridge:
    def __init__(self, base_url: str, token: str = "", transport=None):
        self.client = httpx.AsyncClient(base_url=base_url, headers={"X-Local-Auth": token} if token else {}, timeout=70, trust_env=False, transport=transport)

    async def close(self):
        await self.client.aclose()

    async def request(self, path, params=None, body=None, timeout=70):
        try:
            response = await self.client.request("POST" if body is not None else "GET", path, params=params, json=body, timeout=timeout)
        except httpx.HTTPError as error:
            raise BridgeError("无法连接视频号节点，请检查节点服务、地址和网络") from error
        if response.status_code in (401, 403):
            raise BridgeError("节点授权失败，请更新节点访问令牌", False)
        if response.status_code >= 400:
            raise BridgeError(f"节点请求失败（HTTP {response.status_code}）", response.status_code >= 500 or response.status_code == 429)
        try:
            result = response.json()
        except ValueError as error:
            raise BridgeError("节点返回了非JSON内容，请检查API端口", False) from error
        unwrap(result)
        return result

    async def status(self):
        return await self.request("/api/channels/status", timeout=5)

    async def execute(self, work, task):
        payload = work.payload
        if work.kind == "discover":
            path = "/api/channels/feed/search" if task.kind == "keyword" else "/api/channels/contact/feed/list"
            key = "keyword" if task.kind == "keyword" else "username"
            return await self.request(path, {key: task.target, "next_marker": work.cursor})
        if work.kind == "detail":
            return await self.request("/api/channels/feed/profile", payload)
        if work.kind in ("comments", "replies"):
            return await self.request("/api/channels/feed/comment/list", {**payload, "next_marker": work.cursor})
        raise BridgeError("不支持的任务步骤", False)

    async def download(self, payload, destination: Path):
        # Re-fetch the current signed URL instead of reusing an expired media URL.
        raw = video_detail(await self.request("/api/channels/feed/profile", payload))
        if str(raw["id"]) != str(payload["object_id"]):
            raise BridgeError("下载详情与目标视频不匹配", False)
        media = (raw.get("objectDesc") or {}).get("media") or []
        if not media or not media[0].get("url"):
            raise BridgeError("详情中没有可下载媒体", False)
        asset = media[0]
        params = {"url": str(asset["url"]) + str(asset.get("urlToken") or "")}
        if asset.get("decodeKey"):
            params["key"] = str(asset["decodeKey"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        digest, size = hashlib.sha256(), 0
        try:
            async with self.client.stream("GET", "/api/video/play", params=params, timeout=90) as response:
                if response.status_code != 200:
                    raise BridgeError(f"视频下载失败（HTTP {response.status_code}），稍后将刷新链接重试")
                with destination.open("wb") as handle:
                    async for chunk in response.aiter_bytes(1024 * 256):
                        size += len(chunk)
                        if size > 2 * 1024**3:
                            raise BridgeError("视频超过本版单文件2GB上限", False)
                        digest.update(chunk)
                        handle.write(chunk)
            with destination.open("rb") as handle:
                header = handle.read(32)
            if len(header) < 12 or header[4:8] != b"ftyp":
                raise BridgeError("下载内容未通过MP4文件检查，请检查节点解密能力", False)
            return {"temporary_path": str(destination), "size": size, "sha256": digest.hexdigest()}
        except httpx.HTTPError as error:
            destination.unlink(missing_ok=True)
            raise BridgeError("视频传输中断，将刷新视频地址后重试") from error
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
