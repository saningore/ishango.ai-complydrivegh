from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from complydrive.config import ORG_ADMIN_MODULES
from complydrive.services.fleet import (
    build_import_template,
    commit_excel_import,
    preview_excel_import,
    upsert_driver,
    upsert_vehicle,
)
from complydrive.services.identity import hash_password, normalize_modules, verify_password
from complydrive.store.compliance_store import ComplianceStore


def test_password_and_modules():
    hashed = hash_password("ChangeMe123!")
    assert verify_password("ChangeMe123!", hashed)
    assert not verify_password("wrong", hashed)
    assert normalize_modules(["drivers", "bogus", "vehicles"], role="staff") == ["drivers", "vehicles"]
    assert normalize_modules([], role="org_admin") == list(ORG_ADMIN_MODULES)


def test_upsert_driver_vehicle(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        upsert_driver(
            store.session,
            school_id=store.school_id,
            driver_id="drv999",
            full_name="Test Driver",
            phone="233200000001",
            licence_class="B",
            licence_expiry=date(2027, 1, 1),
        )
        upsert_vehicle(
            store.session,
            school_id=store.school_id,
            vehicle_id="veh999",
            plate_number="GR-9999-26",
            vehicle_type="Sedan",
            roadworthy_expiry=date(2027, 2, 1),
            insurance_expiry=date(2027, 3, 1),
        )
        store.session.commit()
        assert store.get_driver("drv999").full_name == "Test Driver"
        assert store.get_vehicle("veh999").plate_number == "GR-9999-26"
    finally:
        store.close()


def test_excel_preview_and_commit(reference_date, temp_db):
    content = build_import_template()
    preview = preview_excel_import(content)
    assert preview["can_commit"] is True
    assert preview["valid_drivers"] >= 1
    assert preview["valid_vehicles"] >= 1

    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        result = commit_excel_import(store.session, school_id=store.school_id, content=content)
        store.session.commit()
        assert result["drivers_upserted"] >= 1
        assert result["bronze"]["nbytes"] == len(content)
        assert result["checks"]["unique_plates"] is True
        assert store.get_driver("drv100") is not None
        assert store.get_vehicle("veh100") is not None
        headcount = len(store.list_drivers())
        again = commit_excel_import(store.session, school_id=store.school_id, content=content)
        store.session.commit()
        assert again["drivers_upserted"] >= 1
        assert len(store.list_drivers()) == headcount
    finally:
        store.close()


def test_duplicate_plate_blocks_commit():
    workbook = load_workbook(BytesIO(build_import_template()))
    workbook["Vehicles"].append(["veh101", "GR-0000-26", "Sedan", "2027-02-01", "2027-03-01"])
    buf = BytesIO()
    workbook.save(buf)
    preview = preview_excel_import(buf.getvalue())
    assert preview["can_commit"] is False
    assert any(row["error"] and "plate" in row["error"] for row in preview["vehicles"])
