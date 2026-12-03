import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def tenants(tmp_path, monkeypatch):
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "test-platform-admin-key")
    monkeypatch.setenv("CHANNELS_ALLOW_ANONYMOUS", "0")
    monkeypatch.setenv("CHANNELS_ENABLE_SERVER_LOGIN", "0")
    app = create_app(data_dir=tmp_path, start_worker=False)
    with TestClient(app, headers={"X-Requested-With":"channels-console"}) as client:
        admin = {"Authorization":"Bearer test-platform-admin-key"}
        first = client.post("/api/admin/tenants", json={"name":"租户 A", "member_name":"Alice"}, headers=admin).json()
        second = client.post("/api/admin/tenants", json={"name":"租户 B", "member_name":"Bob"}, headers=admin).json()
        extra = client.post(f"/api/admin/tenants/{first['id']}/keys", json={"name":"同事"}, headers=admin).json()
        yield app, client, admin, first, second, extra


def key(member):
    return {"Authorization":"Bearer " + (member.get("member") or member)["key"]}


@pytest.mark.parametrize("platform", ["xhs", "douyin", "kuaishou", "bilibili"])
def test_same_tenant_shares_accounts_but_cross_tenant_cannot_read_or_mutate(tenants, platform):
    app, client, admin, a, b, colleague = tenants
    path = "/api/"+platform+"/accounts"
    result = client.post(path, json={"name":"A's account"}, headers=key(a))
    assert result.status_code == 201, result.text
    account = result.json()
    assert client.get(path, headers=key(colleague)).json()[0]["id"] == account["id"]
    assert client.get(path, headers=key(b)).json() == []
    assert client.patch(path+"/"+account["id"], json={"name":"hijacked"}, headers=key(b)).status_code == 404
    assert client.get(path, headers=admin).json() == []
    assert client.get(path, headers={"X-Tenant-ID":a["id"]}).status_code == 401
    assert client.get("/api/admin/tenants", headers=key(a)).status_code == 403
    assert client.post(path+"/"+account["id"]+"/browser-login", json={}, headers=key(a)).status_code == 409
    # All factory instances and database paths are distinct, including background worker state.
    first, second = app.state.tenancy.apps[a["id"]], app.state.tenancy.apps[b["id"]]
    assert first.state.factory.kw["bind"].url != second.state.factory.kw["bind"].url
    assert first.state.xhs.worker is not second.state.xhs.worker


def test_member_key_revocation_invalidates_only_that_member_and_its_sessions(tenants):
    app, client, admin, a, b, colleague = tenants
    response = client.post("/auth/login", json={"key":a["member"]["key"]})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"] and "SameSite=strict" in response.headers["set-cookie"]
    assert client.get("/auth/me").json()["tenant_id"] == a["id"]
    assert client.get("/api/xhs/accounts").status_code == 200
    client.delete("/api/admin/keys/"+a["member"]["id"], headers=admin)
    assert client.get("/auth/me").status_code == 401
    assert client.get("/api/xhs/accounts", headers=key(a)).status_code == 401
    assert client.get("/api/xhs/accounts", headers=key(colleague)).status_code == 200
    assert client.post("/auth/login", json={"key":a["member"]["key"]}).status_code == 401
    with app.state.tenancy.store.connect() as db:
        serialized = " ".join(str(tuple(row)) for row in db.execute("SELECT * FROM member_keys"))
    assert a["member"]["key"] not in serialized


def test_auth_login_csrf_throttle_logout_and_default_preservation(tenants):
    app, client, admin, a, b, colleague=tenants
    assert client.get("/",follow_redirects=False).headers["location"].startswith("/login")
    assert client.post("/auth/login",json={"key":a["member"]["key"]},headers={"Origin":"https://other.example"}).status_code==403
    assert client.post("/auth/login",json={"key":a["member"]["key"]}).status_code==200
    assert client.post("/api/xhs/accounts",json={"name":"needs csrf"},headers={"X-Requested-With":"wrong"}).status_code==403
    assert client.post("/auth/logout").status_code==200
    assert client.get("/auth/me").status_code==401
    for _ in range(10):
        assert client.post("/auth/login",json={"key":"bad"}).status_code==401
    assert client.post("/auth/login",json={"key":"bad"}).status_code==429
    assert client.get("/api/admin/tenants",headers=admin).json()[0]["id"]=="default"


def test_new_tenant_does_not_reuse_root_database_or_configured_encryption_key(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet, InvalidToken
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "isolated-root-key")
    monkeypatch.setenv("CHANNELS_SECRET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'root.db'}")
    app = create_app(data_dir=tmp_path, start_worker=False)
    with TestClient(app, headers={"Authorization": "Bearer isolated-root-key", "X-Requested-With": "channels-console"}) as client:
        tenant = client.post("/api/admin/tenants", json={"name": "独立租户"}).json()
        child = app.state.tenancy.apps[tenant["id"]]
        assert child.state.factory.kw["bind"].url != app.state.factory.kw["bind"].url
        encrypted = child.state.encryption.encrypt(b"tenant-only")
        with pytest.raises(InvalidToken):
            app.state.encryption.decrypt(encrypted)
        assert (tmp_path / "tenants" / tenant["id"] / ".secret.key").is_file()


