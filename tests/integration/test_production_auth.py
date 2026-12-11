from fastapi.testclient import TestClient

from complydrive.api.main import app, reset_api_caches
from complydrive.config import SUPER_EMAIL, SUPER_PASSWORD


def test_change_password_endpoint(temp_db, monkeypatch):
    reset_api_caches()
    client = TestClient(app)
    # ensure bootstrap
    assert client.get("/health").status_code == 200
    assert client.get("/compliance/dashboard").status_code == 200

    login = client.post("/auth/login", json={"email": SUPER_EMAIL, "password": SUPER_PASSWORD})
    assert login.status_code == 200
    assert login.json().get("must_change_password") is True

    bad = client.post(
        "/auth/change-password",
        json={"current_password": "wrong", "new_password": "BrandNewPass1"},
    )
    assert bad.status_code == 400

    ok = client.post(
        "/auth/change-password",
        json={"current_password": SUPER_PASSWORD, "new_password": "BrandNewPass1"},
    )
    assert ok.status_code == 200

    client.post("/auth/logout")
    again = client.post("/auth/login", json={"email": SUPER_EMAIL, "password": "BrandNewPass1"})
    assert again.status_code == 200
    assert again.json().get("must_change_password") is False


def test_health_includes_env(temp_db):
    reset_api_caches()
    client = TestClient(app)
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert "version" in body
    assert "env" in body
