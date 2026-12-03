"""Distribution and authenticated storage for customer-browser login sessions."""
import io
import json
from importlib import import_module
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def test_legacy_installer_links_lead_to_scan_help(tmp_path, monkeypatch):
    monkeypatch.setenv("CHANNELS_ALLOW_ANONYMOUS", "1")
    app = create_app(data_dir=tmp_path, start_worker=False)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        for path in ("/browser-extension/", "/browser-extension/download", "/browser-extension/install.cmd"):
            response = client.get(path, follow_redirects=False)
            assert response.status_code == 302
            assert response.headers["location"] == "/account-login/"
        assert "无需安装" in client.get("/account-login/").text


@pytest.mark.parametrize("platform,key,domain", [
    ("xhs", "web_session", ".xiaohongshu.com"),
    ("douyin", "sessionid", ".douyin.com"),
    ("kuaishou", "passToken", ".kuaishou.com"),
    ("bilibili", "SESSDATA", ".bilibili.com"),
])
def test_extension_cookie_is_authenticated_and_encrypted(system, monkeypatch, platform, key, domain):
    app, client = system
    prefix = f"/api/{platform}/accounts"
    account = client.post(prefix, json={"name": "customer-browser", "interval": 5}).json()
    cookie = {"name": key, "value": "fixture-client-cookie-secret", "domain": domain, "path": "/", "httpOnly": True, "secure": True, "sameSite": "None", "expires": -1}
    body = {"cookies": json.dumps([cookie])}
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "admin-test-token")
    path = prefix + "/" + account["id"]
    assert client.patch(path, json=body).status_code == 401
    response = client.patch(path, json=body, headers={"Authorization": "Bearer admin-test-token"})
    assert response.status_code == 200
    assert response.json()["has_session"]
    assert "fixture-client-cookie-secret" not in response.text
    model = import_module(f"app.{platform}.models").Account
    with app.state.factory() as session:
        stored = session.get(model, account["id"])
        assert "fixture-client-cookie-secret" not in stored.secret
        decoded = getattr(app.state, platform).worker.decode(stored)
        if platform == "bilibili":
            assert decoded[key] == cookie["value"]
        else:
            assert decoded["cookies"][0]["httpOnly"] is True
            assert decoded["cookies"][0]["value"] == cookie["value"]
