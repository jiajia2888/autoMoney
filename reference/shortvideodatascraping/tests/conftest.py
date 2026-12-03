import pytest
from fastapi.testclient import TestClient
from app.main import create_app


@pytest.fixture(autouse=True)
def allow_legacy_test_anonymous(monkeypatch):
    # Existing unit fixtures use an explicitly local, isolated database without issuing Keys.
    monkeypatch.setenv("CHANNELS_ALLOW_ANONYMOUS", "1")
    monkeypatch.setenv("CHANNELS_ENABLE_SERVER_LOGIN", "1")


@pytest.fixture
def system(tmp_path):
    app = create_app(db_url=f"sqlite:///{tmp_path / 'test.db'}", data_dir=tmp_path, start_worker=False)
    with TestClient(app, headers={"X-Requested-With": "channels-console"}) as client:
        yield app, client

