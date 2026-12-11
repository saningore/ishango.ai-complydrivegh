from fastapi.testclient import TestClient

from complydrive.api.main import app, reset_api_caches
from complydrive.config import SUPER_EMAIL, SUPER_PASSWORD


def test_login_create_school_invite_fleet(temp_db, monkeypatch):
    monkeypatch.setenv("COMPLYDRIVE_AUTH_DISABLED", "0")
    # Force re-read is not needed; session auth works regardless of AUTH_DISABLED
    reset_api_caches()
    client = TestClient(app)

    # Bootstrap via health/ready or dashboard with auth disabled path first
    monkeypatch.setenv("COMPLYDRIVE_AUTH_DISABLED", "1")
    from complydrive import config as cfg
    from complydrive.services import auth as auth_mod

    monkeypatch.setattr(cfg, "AUTH_DISABLED", True)
    monkeypatch.setattr(auth_mod, "AUTH_DISABLED", True)

    # Ensure DB seeded
    assert client.get("/compliance/dashboard").status_code == 200

    login = client.post("/auth/login", json={"email": SUPER_EMAIL, "password": SUPER_PASSWORD})
    assert login.status_code == 200, login.text
    assert login.json()["is_super_admin"] is True

    create = client.post(
        "/admin/schools",
        json={"school_id": "tema-drive-01", "name": "Tema Drive", "plan": "growth"},
    )
    assert create.status_code == 200, create.text

    invite = client.post(
        "/admin/schools/tema-drive-01/invite-admin",
        json={"email": "admin@tema.test"},
    )
    assert invite.status_code == 200, invite.text
    token = invite.json()["invite_token"]

    # Accept invite in a fresh client (new session cookie)
    client2 = TestClient(app)
    accepted = client2.post(
        "/auth/accept-invite",
        json={"token": token, "password": "TemaAdmin1!", "full_name": "Tema Admin"},
    )
    assert accepted.status_code == 200, accepted.text

    headers = {"X-School-Id": "tema-drive-01"}
    driver = client2.post(
        "/compliance/drivers",
        headers=headers,
        json={
            "driver_id": "drv-tema-1",
            "full_name": "Kojo Tema",
            "phone": "233201111111",
            "licence_class": "B",
            "licence_expiry": "2027-05-01",
        },
    )
    assert driver.status_code == 200, driver.text

    from complydrive.services.fleet import build_import_template

    content = build_import_template()
    preview = client2.post(
        "/compliance/import/excel?commit=false",
        headers=headers,
        files={
            "file": (
                "import.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["can_commit"] is True

    committed = client2.post(
        "/compliance/import/excel?commit=true",
        headers=headers,
        files={
            "file": (
                "import.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert committed.status_code == 200, committed.text
    assert committed.json()["drivers_upserted"] >= 1

    staff_invite = client2.post(
        "/schools/tema-drive-01/invites",
        headers=headers,
        json={"email": "staff@tema.test", "role": "staff", "modules": ["drivers"]},
    )
    assert staff_invite.status_code == 200, staff_invite.text

    me = client2.get("/auth/me")
    assert me.status_code == 200
    assert any(s["school_id"] == "tema-drive-01" for s in me.json()["schools"])
