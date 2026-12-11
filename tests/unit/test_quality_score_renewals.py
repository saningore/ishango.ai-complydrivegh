from datetime import date

import pandas as pd

from complydrive.services.compliance_score import compute_compliance_score
from complydrive.services.quality import validate_ops_frames
from complydrive.services.renewals import default_new_expiry, record_renewal
from complydrive.services.reports import build_weekly_digest, export_documents_csv
from complydrive.store.compliance_store import ComplianceStore


def test_validate_ops_frames_ok():
    drivers = pd.read_csv("data/raw/drivers.csv")
    vehicles = pd.read_csv("data/raw/vehicles.csv")
    renewals = pd.read_csv("data/raw/renewal_history.csv")
    report = validate_ops_frames(drivers, vehicles, renewals)
    assert report.ok


def test_validate_ops_frames_catches_orphan_renewal():
    drivers = pd.read_csv("data/raw/drivers.csv")
    vehicles = pd.read_csv("data/raw/vehicles.csv")
    renewals = pd.read_csv("data/raw/renewal_history.csv")
    bad = renewals.copy()
    bad.loc[0, "driver_id"] = "drv999"
    report = validate_ops_frames(drivers, vehicles, bad)
    assert not report.ok
    assert any("unknown drivers" in e for e in report.errors)


def test_compliance_score_and_digest(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        score = compute_compliance_score(store)
        assert 0 <= score["score"] <= 100
        assert score["band"] in {"healthy", "watch", "critical"}
        digest = build_weekly_digest(store)
        assert digest["school_id"] == store.school_id
        assert "action_items" in digest
        csv_text = export_documents_csv(store)
        assert "doc_type" in csv_text
        assert "LICENCE" in csv_text
    finally:
        store.close()


def test_record_renewal_licence(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        new_exp = default_new_expiry(reference_date)
        result = record_renewal(
            store.session,
            school_id=store.school_id,
            entity_type="driver",
            entity_id="drv004",
            doc_type="LICENCE",
            new_expiry=new_exp,
            renewed_on=reference_date,
            actor="test",
        )
        store.session.commit()
        assert result["was_late"] is True
        driver = store.get_driver("drv004")
        assert driver is not None
        assert driver.licence_expiry == new_exp.isoformat()
    finally:
        store.close()


def test_default_new_expiry_leap_safe():
    assert default_new_expiry(date(2024, 2, 29)) >= date(2025, 2, 28)
