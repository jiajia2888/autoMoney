"""Integration checks for the single-port, five-platform workbench."""
import asyncio
from importlib import import_module

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


OVERVIEWS = ["/api/overview", "/api/xhs/overview", "/api/douyin/overview", "/api/kuaishou/overview", "/api/bilibili/overview"]


def test_frp_public_host_keeps_api_auth_and_origin_checks(tmp_path, monkeypatch):
    monkeypatch.setenv("CHANNELS_ALLOWED_HOSTS", "127.0.0.1,localhost,203.0.113.10")
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "public-access-test-token")
    app = create_app(data_dir=tmp_path, start_worker=False)
    origin = "http://203.0.113.10:8865"
    with TestClient(app, base_url=origin) as client:
        assert client.get("/healthz").status_code == 200
        for path in ("/", "/xhs", "/douyin", "/kuaishou", "/bilibili"):
            assert client.get(path).status_code == 200, path
        headers = {"Authorization": "Bearer public-access-test-token"}
        for path in OVERVIEWS:
            assert client.get(path).status_code == 401, path
            assert client.get(path, headers=headers).status_code == 200, path
        assert client.get("/healthz", headers={"Host": "untrusted.example"}).status_code == 400
        assert client.get("http://127.0.0.1:8765/healthz").status_code == 200
        # An invalid payload verifies public-origin writes reach validation without creating data.
        for path in ("/api/tasks", "/api/xhs/tasks", "/api/douyin/tasks", "/api/kuaishou/tasks", "/api/bilibili/tasks"):
            assert client.post(path, json={}, headers=headers).status_code == 403, path
            write_headers = {**headers, "X-Requested-With": "channels-console", "Origin": origin}
            assert client.post(path, json={}, headers=write_headers).status_code == 422, path
            write_headers["Origin"] = "https://untrusted.example"
            assert client.post(path, json={}, headers=write_headers).status_code == 403, path


def test_all_platforms_share_one_app_and_access_token(tmp_path, monkeypatch):
    monkeypatch.setenv("CHANNELS_ADMIN_TOKEN", "shared-workbench-token")
    app = create_app(data_dir=tmp_path, start_worker=False)
    with TestClient(app) as client:
        health = client.get("/healthz").json()
        assert health["service"] == "jiliu-workbench"
        assert health["mode"] == "unified"
        assert set(health["platforms"]) == {"channels", "xhs", "douyin", "kuaishou", "bilibili"}
        for path in ("/", "/xhs", "/douyin", "/kuaishou", "/bilibili"):
            assert client.get(path, follow_redirects=False).status_code == 302
            response = client.get(path, headers={"Authorization": "Bearer shared-workbench-token"})
            assert response.status_code == 200, path
            assert 'id="platform-nav"' in response.text
        for asset in ("platform-nav.js", "platform-nav.css"):
            assert client.get("/workbench-static/" + asset).status_code == 200
        for path in OVERVIEWS:
            assert client.get(path).status_code == 401, path
            assert client.get(path, headers={"Authorization": "Bearer shared-workbench-token"}).status_code == 200, path


def test_unified_lifespan_runs_and_stops_every_scheduler(tmp_path, monkeypatch):
    app = create_app(data_dir=tmp_path, start_worker=True)
    started, stopped = set(), set()
    workers = {"channels": app.state.worker, **{name: getattr(app.state, name).worker for name in ("xhs", "douyin", "kuaishou", "bilibili")}}

    def runner(name):
        async def run():
            started.add(name)
            try:
                await asyncio.Event().wait()
            finally:
                stopped.add(name)
        return run

    for name, worker in workers.items():
        monkeypatch.setattr(worker, "run", runner(name))
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert started == set(workers)
    assert stopped == set(workers)


def test_api_only_mode_starts_no_collectors(tmp_path, monkeypatch):
    monkeypatch.setenv("CHANNELS_INLINE_WORKER", "0")
    app = create_app(data_dir=tmp_path)

    async def unexpected_run():
        raise AssertionError("API-only mode must not schedule collection")

    monkeypatch.setattr(app.state.worker, "run", unexpected_run)
    for name in ("xhs", "douyin", "kuaishou", "bilibili"):
        monkeypatch.setattr(getattr(app.state, name).worker, "run", unexpected_run)
    with TestClient(app) as client:
        for path in OVERVIEWS:
            assert client.get(path).status_code == 200


@pytest.mark.parametrize("platform", ["xhs", "douyin", "kuaishou"])
def test_standalone_scheduler_is_not_reported_as_unified(tmp_path, monkeypatch, platform):
    monkeypatch.setenv("CHANNELS_DATA_DIR", str(tmp_path))
    app = import_module(f"app.{platform}.server").create_app()

    async def idle():
        await asyncio.Event().wait()

    monkeypatch.setattr(getattr(app.state, platform).worker, "run", idle)
    with TestClient(app) as client:
        assert client.get("/healthz").json()["mode"] == "standalone"
