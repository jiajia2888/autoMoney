import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from scan_fixtures import FACTORIES, KWARGS, reset


@pytest.fixture
def workbench(tmp_path, monkeypatch):
    reset()
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "scan-admin-fixture")
    monkeypatch.setenv("CHANNELS_ALLOW_ANONYMOUS", "0")
    monkeypatch.setenv("CHANNELS_ENABLE_SERVER_LOGIN", "0")
    app = create_app(data_dir=tmp_path, start_worker=False, **KWARGS)
    with TestClient(app, headers={"X-Requested-With": "channels-console"}) as client:
        admin = {"Authorization": "Bearer scan-admin-fixture"}
        tenant = client.post("/api/admin/tenants", json={"name": "扫码租户"}, headers=admin).json()
        other = client.post("/api/admin/tenants", json={"name": "其他租户"}, headers=admin).json()
        colleague = client.post(f"/api/admin/tenants/{tenant['id']}/keys", json={"name": "同事"}, headers=admin).json()
        yield app, client, admin, tenant, other, colleague
    reset()


def auth(value):
    return {"Authorization": "Bearer " + (value.get("member") or value)["key"]}


def settled(client, platform, login_id, headers):
    deadline = time.time() + 7
    while time.time() < deadline:
        value = client.get(f"/api/{platform}/logins/{login_id}", headers=headers).json()
        if value["status"] != "pending":
            return value
        time.sleep(.05)
    raise AssertionError(value)


@pytest.mark.parametrize("platform", list(FACTORIES))
def test_scan_session_is_tenant_scoped_and_only_confirmed_identity_is_saved(workbench, platform):
    app, client, admin, tenant, other, colleague = workbench
    headers = auth(tenant)
    path = f"/api/{platform}"
    account = client.post(path + "/accounts", json={"name": "手机扫码账号"}, headers=headers).json()
    response = client.post(path + f"/accounts/{account['id']}/login", headers=headers)
    assert response.status_code == 200, response.text
    attempt = response.json()
    assert attempt["qr"].startswith("data:image/")
    assert "scan-private" not in response.text
    assert client.get(path + "/logins/" + attempt["id"], headers=auth(other)).status_code == 404
    assert client.get(path + "/logins/" + attempt["id"], headers=auth(colleague)).json()["qr"] == attempt["qr"]
    time.sleep(2.2)
    assert not client.get(path + "/accounts", headers=headers).json()[0]["has_session"]
    FACTORIES[platform].completed = True
    done = settled(client, platform, attempt["id"], headers)
    assert done["status"] == "succeeded", done
    assert "qr" not in done
    shared = client.get(path + "/accounts", headers=auth(colleague))
    assert shared.json()[0]["state"] == "ready"
    assert "scan-private" not in shared.text
    child = app.state.tenancy.apps[tenant["id"]]
    module = getattr(child.state, platform)
    with child.state.factory() as db:
        from importlib import import_module
        row = db.scalar(select(import_module(f"app.{platform}.models").Account))
        assert row.secret and "scan-private" not in row.secret
        assert "scan-private-session" in str(module.worker.decode(row))


@pytest.mark.parametrize("platform", list(FACTORIES))
def test_cancel_and_key_revocation_preserve_existing_cookie(workbench, platform):
    app, client, admin, tenant, other, colleague = workbench
    headers = auth(tenant)
    path = f"/api/{platform}"
    factory = FACTORIES[platform]
    cookie = factory.cookie if platform != "bilibili" else "SESSDATA=scan-private-session; bili_jct=scan-csrf; DedeUserID=123"
    account = client.post(path + "/accounts", json={"name": "已有账号", "cookies": cookie}, headers=headers).json()
    child = app.state.tenancy.apps[tenant["id"]]
    from importlib import import_module
    model = import_module(f"app.{platform}.models").Account
    with child.state.factory() as db:
        original = db.get(model, account["id"]).secret
    first = client.post(path + f"/accounts/{account['id']}/login", headers=headers).json()
    assert client.post(path + f"/logins/{first['id']}/cancel", headers=headers).status_code == 200
    second = client.post(path + f"/accounts/{account['id']}/login", headers=headers).json()
    assert second["id"] != first["id"]
    getattr(child.state, platform).logins[second["id"]]["expires_at"] = time.time() - 1
    assert settled(client, platform, second["id"], headers)["status"] == "expired"
    second = client.post(path + f"/accounts/{account['id']}/login", headers=headers).json()
    assert client.delete("/api/admin/keys/" + tenant["member"]["id"], headers=admin).status_code == 200
    factory.completed = True
    done = settled(client, platform, second["id"], auth(colleague))
    assert done["status"] == "failed", done
    with child.state.factory() as db:
        assert db.get(model, account["id"]).secret == original
    assert client.patch("/api/admin/tenants/" + tenant["id"], json={"enabled": False}, headers=admin).status_code == 200
    assert tenant["id"] not in app.state.tenancy.apps
    assert client.get(path + "/accounts", headers=auth(colleague)).status_code == 401
