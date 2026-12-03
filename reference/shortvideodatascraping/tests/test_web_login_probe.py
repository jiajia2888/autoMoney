import json

import httpx
import pytest

from app.security import cipher
from app.web_login_probe import WebLoginProbe, LoginProbeError, inspect_payload, profile_identity


@pytest.mark.parametrize("kind,cookie_name,identity", [
    ("promote", "promotewebsessionid", {"selfAccountInfo": {"username": "v-test@finder"}}),
    ("assistant", "sessionid", {"finderUser": {"finderUsername": "v-test@finder"}}),
])
def test_independent_login_flow_and_encrypted_cookie(tmp_path, kind, cookie_name, identity):
    calls = []
    def handler(request):
        calls.append(request)
        if request.url.path.endswith(("auth_login_token", "auth_login_code")):
            return httpx.Response(201, json={"data": {"token": "test-qr-token"}})
        if request.url.path.endswith("auth_login_status"):
            assert json.loads(request.content) == {"token": "test-qr-token"}
            assert (request.url.params.get("token") == "test-qr-token") == (kind == "assistant")
            return httpx.Response(201, json={"data": {"status": 1, "acctStatus": 1}}, headers={"Set-Cookie": f"{cookie_name}=private-test-cookie; Path=/; Secure; HttpOnly"})
        assert request.headers["cookie"] == f"{cookie_name}=private-test-cookie"
        return httpx.Response(200, json={"data": identity})
    probe = WebLoginProbe(kind, transport=httpx.MockTransport(handler))
    try:
        assert probe.create().startswith("https://channels.weixin.qq.com/")
        assert probe.poll() == "CONFIRMED"
        payload, summary = probe.profile()
        assert summary["accepted"]
        assert profile_identity(kind, payload) == "v-test@finder"
        path = probe.save(tmp_path, payload)
        assert b"private-test-cookie" not in path.read_bytes()
        saved = json.loads(cipher(tmp_path).decrypt(path.read_bytes()))
        assert saved["cookies"][0]["value"] == "private-test-cookie"
        assert len(calls) == 3
    finally:
        probe.close()


def test_confirmed_without_cookie_is_not_a_session():
    def handler(request):
        if request.url.path.endswith("auth_login_token"):
            return httpx.Response(201, json={"data": {"token": "test-token"}})
        return httpx.Response(201, json={"data": {"status": 1, "acctStatus": 1}})
    probe = WebLoginProbe("promote", transport=httpx.MockTransport(handler))
    try:
        probe.create()
        with pytest.raises(LoginProbeError, match="Cookie"):
            probe.poll()
    finally:
        probe.close()


def test_error_and_report_do_not_echo_credentials():
    secret = "never-echo-this-session"
    payload = {"errCode": 300330, "errMsg": secret, "data": {"token": secret}}
    assert not inspect_payload(payload)["accepted"]
    assert secret not in json.dumps(inspect_payload(payload))
    probe = WebLoginProbe("assistant", transport=httpx.MockTransport(lambda request: httpx.Response(201, json=payload)))
    try:
        with pytest.raises(LoginProbeError) as error:
            probe.create()
        assert secret not in str(error.value)
    finally:
        probe.close()


def test_http_success_does_not_override_platform_error():
    assert not inspect_payload({"data": {"baseResp": {"errcode": -333}}}, 201)["accepted"]
    assert not inspect_payload({"error": {"rpcResult": {"returnCode": -334}}}, 201)["accepted"]
    assert profile_identity("assistant", {"data": {"finderUser": {"username": "wrong-field"}}}) is None
