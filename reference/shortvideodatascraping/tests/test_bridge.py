from pathlib import Path
import httpx
import pytest
from app.bridge import Bridge, BridgeError, page, readiness


def envelope(data):
    return {"code": 0, "data": {"errCode": 0, "data": data}}


def test_nested_errors_are_not_empty_success():
    with pytest.raises(BridgeError):
        page({"code": 0, "data": {"errCode": 1, "data": {"objectList": []}}}, ("objectList",))
    with pytest.raises(BridgeError):
        page(envelope({"unexpected": []}), ("objectList",))
    assert page(envelope({"objectList": [], "lastBuffer": "next"}), ("objectList",)) == ([], "next")


def test_connection_is_not_equivalent_to_readiness():
    state, caps, _ = readiness(envelope({"connected": True, "clients": 1, "ready_clients": 1, "search_ready_clients": 0}))
    assert state == "waiting_client" and not caps["search"]
    state, _, _ = readiness(envelope({"client_list": [{"fresh": True}, {"fresh": True}], "search_ready_clients": 2}))
    assert state == "multiple_sessions"


async def test_http_errors_do_not_leak_node_token():
    def handler(request):
        assert request.headers["X-Local-Auth"] == "private-node-token"
        return httpx.Response(403, json={"error": "private-node-token"})
    bridge = Bridge("http://node.test", "private-node-token", transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(BridgeError) as result:
            await bridge.status()
        assert "private-node-token" not in str(result.value)
        assert not result.value.retryable
    finally:
        await bridge.close()


async def test_download_uses_upstream_decryption_and_checks_file(tmp_path):
    data = b"\x00\x00\x00\x18ftypisom" + b"video-body" * 16
    def handler(request):
        if request.url.path == "/api/channels/feed/profile":
            return httpx.Response(200, json=envelope({"object": {"id": "100", "objectDesc": {"media": [{"url": "https://video.qq.com/video", "urlToken": "?token=abc", "decodeKey": "18446744073709551615"}]}}}))
        assert request.url.path == "/api/video/play"
        assert request.url.params["key"] == "18446744073709551615"
        assert request.url.params["url"].endswith("?token=abc")
        return httpx.Response(200, content=data)
    bridge = Bridge("http://node.test", transport=httpx.MockTransport(handler))
    try:
        result = await bridge.download({"object_id": "100"}, tmp_path / "file.part")
        assert result["size"] == len(data)
        assert Path(result["temporary_path"]).read_bytes() == data
    finally:
        await bridge.close()


async def test_failed_download_does_not_leave_a_fake_video(tmp_path):
    def handler(request):
        if request.url.path.endswith("profile"):
            return httpx.Response(200, json=envelope({"object": {"id": "100", "objectDesc": {"media": [{"url": "https://video.qq.com/a"}]}}}))
        return httpx.Response(200, text="<html>login required</html>")
    bridge = Bridge("http://node.test", transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(BridgeError):
            await bridge.download({"object_id": "100"}, tmp_path / "file.part")
        assert not (tmp_path / "file.part").exists()
    finally:
        await bridge.close()

