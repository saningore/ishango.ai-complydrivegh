from fastapi.testclient import TestClient

from complydrive.api.main import app, reset_api_caches


def test_pilot_and_calendar_endpoints(temp_db):
    reset_api_caches()
    client = TestClient(app)
    board = client.get("/compliance/pilot/board")
    assert board.status_code == 200, board.text
    body = board.json()
    assert body["summary"]["overdue"] >= 0
    assert body["next_actions"]

    cal = client.get("/compliance/calendar?horizon_days=60")
    assert cal.status_code == 200
    assert "items" in cal.json()

    weeks = client.get("/compliance/calendar/weeks")
    assert weeks.status_code == 200
    assert "buckets" in weeks.json()

    csv_zip = client.get("/compliance/import/templates.csv.zip")
    assert csv_zip.status_code == 200
    assert csv_zip.headers["content-type"].startswith("application/zip")
