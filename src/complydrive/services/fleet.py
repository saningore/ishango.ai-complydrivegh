from __future__ import annotations

import io
from datetime import date, datetime
from io import BytesIO
from typing import Any

import pandas as pd
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import Driver, Vehicle
from complydrive.domain.models import DriverProfile, VehicleProfile
from complydrive.domain.status import parse_date as parse_iso_date
from complydrive.store.compliance_store import ComplianceStore

DRIVER_COLUMNS = ["driver_id", "full_name", "phone", "licence_class", "licence_expiry"]
VEHICLE_COLUMNS = [
    "vehicle_id",
    "plate_number",
    "vehicle_type",
    "roadworthy_expiry",
    "insurance_expiry",
]


def _parse_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None or (isinstance(value, float) and pd.isna(value)):
        raise ValueError("date is required")
    # Excel serials sometimes arrive as floats
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return pd.Timestamp.fromordinal(datetime(1899, 12, 30).toordinal() + int(value)).date()
        except Exception as exc:
            raise ValueError("date is required") from exc
    return parse_iso_date(str(value))


def upsert_driver(
    session: Session,
    *,
    school_id: str,
    driver_id: str,
    full_name: str,
    phone: str,
    licence_class: str,
    licence_expiry: date | str,
) -> Driver:
    driver_id = driver_id.strip()
    if not driver_id:
        raise ValueError("driver_id is required")
    expiry = _parse_date(licence_expiry)
    row = session.scalar(
        select(Driver).where(Driver.school_id == school_id, Driver.driver_id == driver_id)
    )
    if row:
        row.full_name = full_name.strip()
        row.phone = str(phone).strip()
        row.licence_class = licence_class.strip()
        row.licence_expiry = expiry
    else:
        row = Driver(
            school_id=school_id,
            driver_id=driver_id,
            full_name=full_name.strip(),
            phone=str(phone).strip(),
            licence_class=licence_class.strip(),
            licence_expiry=expiry,
        )
        session.add(row)
    session.flush()
    return row


def delete_driver(session: Session, *, school_id: str, driver_id: str) -> bool:
    row = session.scalar(
        select(Driver).where(Driver.school_id == school_id, Driver.driver_id == driver_id)
    )
    if not row:
        return False
    session.delete(row)
    session.flush()
    return True


def upsert_vehicle(
    session: Session,
    *,
    school_id: str,
    vehicle_id: str,
    plate_number: str,
    vehicle_type: str,
    roadworthy_expiry: date | str,
    insurance_expiry: date | str,
) -> Vehicle:
    vehicle_id = vehicle_id.strip()
    if not vehicle_id:
        raise ValueError("vehicle_id is required")
    row = session.scalar(
        select(Vehicle).where(Vehicle.school_id == school_id, Vehicle.vehicle_id == vehicle_id)
    )
    rw = _parse_date(roadworthy_expiry)
    ins = _parse_date(insurance_expiry)
    if row:
        row.plate_number = plate_number.strip()
        row.vehicle_type = vehicle_type.strip()
        row.roadworthy_expiry = rw
        row.insurance_expiry = ins
    else:
        row = Vehicle(
            school_id=school_id,
            vehicle_id=vehicle_id,
            plate_number=plate_number.strip(),
            vehicle_type=vehicle_type.strip(),
            roadworthy_expiry=rw,
            insurance_expiry=ins,
        )
        session.add(row)
    session.flush()
    return row


def delete_vehicle(session: Session, *, school_id: str, vehicle_id: str) -> bool:
    row = session.scalar(
        select(Vehicle).where(Vehicle.school_id == school_id, Vehicle.vehicle_id == vehicle_id)
    )
    if not row:
        return False
    session.delete(row)
    session.flush()
    return True


def build_import_template() -> bytes:
    wb = Workbook()
    ws_d = wb.active
    ws_d.title = "Drivers"
    ws_d.append(DRIVER_COLUMNS)
    ws_d.append(["drv100", "Sample Driver", "233200000000", "B", "2027-01-15"])
    ws_v = wb.create_sheet("Vehicles")
    ws_v.append(VEHICLE_COLUMNS)
    ws_v.append(["veh100", "GR-0000-26", "Sedan", "2027-01-15", "2027-06-01"])
    # Guidance sheet for schools migrating from paper/spreadsheets
    ws_g = wb.create_sheet("How_to_migrate")
    for line in (
        ["ComplyDrive spreadsheet migration"],
        ["1. Replace sample rows with your school’s drivers and vehicles."],
        ["2. Dates must be YYYY-MM-DD (example: 2027-01-15)."],
        ["3. Keep column headers exactly as provided."],
        ["4. Preview import in the app, fix any red rows, then confirm."],
        ["5. After import, open the yard and send the morning email, WhatsApp, and SMS."],
        ["Drivers columns", ", ".join(DRIVER_COLUMNS)],
        ["Vehicles columns", ", ".join(VEHICLE_COLUMNS)],
    ):
        ws_g.append(line)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_csv_templates_zip() -> bytes:
    """Zip of drivers.csv + vehicles.csv for schools that already live in spreadsheets."""
    import csv
    import zipfile

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        drivers = io.StringIO()
        w = csv.writer(drivers)
        w.writerow(DRIVER_COLUMNS)
        w.writerow(["drv100", "Sample Driver", "233200000000", "B", "2027-01-15"])
        zf.writestr("drivers.csv", drivers.getvalue())
        vehicles = io.StringIO()
        w = csv.writer(vehicles)
        w.writerow(VEHICLE_COLUMNS)
        w.writerow(["veh100", "GR-0000-26", "Sedan", "2027-01-15", "2027-06-01"])
        zf.writestr("vehicles.csv", vehicles.getvalue())
        zf.writestr(
            "README.txt",
            "Fill drivers.csv and vehicles.csv, then upload the Excel workbook "
            "(preferred) or ask an admin to import via the ComplyDrive UI.\n"
            "Date format: YYYY-MM-DD.\n",
        )
    return buf.getvalue()


def _frame_from_excel(content: bytes, sheet: str, columns: list[str]) -> pd.DataFrame:
    try:
        df = pd.read_excel(BytesIO(content), sheet_name=sheet, engine="openpyxl")
    except ValueError as exc:
        raise ValueError(f"Missing sheet '{sheet}'") from exc
    df.columns = [str(c).strip() for c in df.columns]
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"Sheet '{sheet}' missing columns: {', '.join(missing)}")
    return df[columns].dropna(how="all")


def preview_excel_import(content: bytes) -> dict:
    drivers_df = _frame_from_excel(content, "Drivers", DRIVER_COLUMNS)
    vehicles_df = _frame_from_excel(content, "Vehicles", VEHICLE_COLUMNS)

    driver_rows: list[dict] = []
    vehicle_rows: list[dict] = []

    for idx, row in drivers_df.iterrows():
        excel_row = int(idx) + 2
        try:
            payload = {
                "driver_id": str(row["driver_id"]).strip(),
                "full_name": str(row["full_name"]).strip(),
                "phone": str(row["phone"]).strip(),
                "licence_class": str(row["licence_class"]).strip(),
                "licence_expiry": _parse_date(row["licence_expiry"]).isoformat(),
            }
            if not payload["driver_id"] or payload["driver_id"].lower() == "nan":
                raise ValueError("driver_id is required")
            if not payload["full_name"] or payload["full_name"].lower() == "nan":
                raise ValueError("full_name is required")
            driver_rows.append({"row": excel_row, "ok": True, "data": payload, "error": None})
        except Exception as exc:  # noqa: BLE001
            driver_rows.append({"row": excel_row, "ok": False, "data": None, "error": str(exc)})

    for idx, row in vehicles_df.iterrows():
        excel_row = int(idx) + 2
        try:
            payload = {
                "vehicle_id": str(row["vehicle_id"]).strip(),
                "plate_number": str(row["plate_number"]).strip(),
                "vehicle_type": str(row["vehicle_type"]).strip(),
                "roadworthy_expiry": _parse_date(row["roadworthy_expiry"]).isoformat(),
                "insurance_expiry": _parse_date(row["insurance_expiry"]).isoformat(),
            }
            if not payload["vehicle_id"] or payload["vehicle_id"].lower() == "nan":
                raise ValueError("vehicle_id is required")
            vehicle_rows.append({"row": excel_row, "ok": True, "data": payload, "error": None})
        except Exception as exc:  # noqa: BLE001
            vehicle_rows.append({"row": excel_row, "ok": False, "data": None, "error": str(exc)})

    _reject_later_duplicates(driver_rows, "driver_id", "duplicate driver_id in this workbook")
    _reject_later_duplicates(vehicle_rows, "vehicle_id", "duplicate vehicle_id in this workbook")
    _reject_later_duplicates(vehicle_rows, "plate_number", "duplicate plate in this workbook", casefold=True)

    return {
        "drivers": driver_rows,
        "vehicles": vehicle_rows,
        "valid_drivers": sum(1 for r in driver_rows if r["ok"]),
        "invalid_drivers": sum(1 for r in driver_rows if not r["ok"]),
        "valid_vehicles": sum(1 for r in vehicle_rows if r["ok"]),
        "invalid_vehicles": sum(1 for r in vehicle_rows if not r["ok"]),
        "can_commit": all(r["ok"] for r in driver_rows + vehicle_rows)
        and (len(driver_rows) + len(vehicle_rows)) > 0,
    }


def _reject_later_duplicates(rows: list[dict], field: str, message: str, *, casefold: bool = False) -> None:
    seen: set[str] = set()
    for row in rows:
        if not row["ok"] or not row.get("data"):
            continue
        raw = str(row["data"].get(field, "")).strip()
        key = raw.upper() if casefold else raw
        if not key:
            continue
        if key in seen:
            row["ok"] = False
            row["error"] = message
            row["data"] = None
            continue
        seen.add(key)


def commit_excel_import(session: Session, *, school_id: str, content: bytes) -> dict:
    preview = preview_excel_import(content)
    if not preview["can_commit"]:
        raise ValueError("Import has validation errors; fix the workbook and retry")
    drivers_upserted = 0
    vehicles_upserted = 0
    for item in preview["drivers"]:
        data = item["data"]
        upsert_driver(session, school_id=school_id, **data)
        drivers_upserted += 1
    for item in preview["vehicles"]:
        data = item["data"]
        upsert_vehicle(session, school_id=school_id, **data)
        vehicles_upserted += 1
    session.flush()
    from complydrive.pipeline.checks import workbook_layers

    return {
        "drivers_upserted": drivers_upserted,
        "vehicles_upserted": vehicles_upserted,
        "preview": preview,
        **workbook_layers(content, preview),
    }


def driver_profile(store: ComplianceStore, driver_id: str) -> DriverProfile | None:
    return store.get_driver(driver_id)


def vehicle_profile(store: ComplianceStore, vehicle_id: str) -> VehicleProfile | None:
    return store.get_vehicle(vehicle_id)
