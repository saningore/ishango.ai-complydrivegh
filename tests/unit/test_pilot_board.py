from complydrive.services.fleet import build_csv_templates_zip, build_import_template
from complydrive.services.pilot import upcoming_calendar, pilot_board
from complydrive.store.compliance_store import ComplianceStore


def test_pilot_board_and_calendar(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        board = pilot_board(store)
        assert board["pilot_focus"] == ["licence_tracking", "vehicle_documents", "renewal_reminders"]
        assert "summary" in board
        assert board["summary"]["overdue"] >= 1
        assert board["next_actions"]
        assert "spreadsheet" in board["migration_tip"].lower() or "Excel" in board["migration_tip"]

        cal = upcoming_calendar(store, horizon_days=90)
        assert cal["count"] >= 1
        # Sorted overdue first
        assert cal["items"][0]["status"] in {"OVERDUE", "DUE_SOON"}
        urgencies = [i["urgency"] for i in cal["items"]]
        assert urgencies == sorted(urgencies)
    finally:
        store.close()


def test_migration_templates_include_guidance():
    xlsx = build_import_template()
    assert len(xlsx) > 100
    zipped = build_csv_templates_zip()
    assert len(zipped) > 50
    assert zipped[:2] == b"PK"  # zip magic
