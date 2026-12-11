"""Asset checks for the school tables the model is allowed to read."""

from __future__ import annotations

import hashlib

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from complydrive.db.models import Driver, RenewalEvent, Vehicle
from complydrive.domain.status import parse_date


def check_unique_plates(session: Session, school_id: str) -> dict:
    plates = list(
        session.scalars(select(Vehicle.plate_number).where(Vehicle.school_id == school_id)).all()
    )
    normalized = [str(plate).strip().upper() for plate in plates if str(plate).strip()]
    duplicates = sorted({plate for plate in normalized if normalized.count(plate) > 1})
    return {"name": "unique_plates", "passed": not duplicates, "duplicates": duplicates}


def check_expiry_dates(session: Session, school_id: str) -> dict:
    bad: list[str] = []
    drivers = session.scalars(select(Driver).where(Driver.school_id == school_id)).all()
    vehicles = session.scalars(select(Vehicle).where(Vehicle.school_id == school_id)).all()
    for driver in drivers:
        try:
            parse_date(driver.licence_expiry)
        except ValueError:
            bad.append(f"driver {driver.driver_id} licence")
    for vehicle in vehicles:
        for label, value in (("roadworthy", vehicle.roadworthy_expiry), ("insurance", vehicle.insurance_expiry)):
            try:
                parse_date(value)
            except ValueError:
                bad.append(f"vehicle {vehicle.vehicle_id} {label}")
    return {"name": "expiry_dates", "passed": not bad, "invalid": bad}


def check_both_renewal_outcomes(session: Session, school_id: str) -> dict:
    late = int(
        session.scalar(
            select(func.count())
            .select_from(RenewalEvent)
            .where(RenewalEvent.school_id == school_id, RenewalEvent.was_late.is_(True))
        )
        or 0
    )
    on_time = int(
        session.scalar(
            select(func.count())
            .select_from(RenewalEvent)
            .where(RenewalEvent.school_id == school_id, RenewalEvent.was_late.is_(False))
        )
        or 0
    )
    return {
        "name": "both_renewal_outcomes",
        "passed": late > 0 and on_time > 0,
        "late": late,
        "on_time": on_time,
    }


def workbook_layers(content: bytes, preview: dict) -> dict:
    """Bronze is the file. Silver is the valid rows. Gold is what will be written."""
    drivers = [row["data"] for row in preview["drivers"] if row["ok"] and row.get("data")]
    vehicles = [row["data"] for row in preview["vehicles"] if row["ok"] and row.get("data")]
    driver_ids = [row["driver_id"] for row in drivers]
    plates = [str(row["plate_number"]).strip().upper() for row in vehicles]
    checks = {
        "parseable_expiries": preview["invalid_drivers"] == 0 and preview["invalid_vehicles"] == 0,
        "unique_driver_ids": len(driver_ids) == len(set(driver_ids)),
        "unique_plates": len(plates) == len(set(plates)),
    }
    return {
        "bronze": {
            "sha256": hashlib.sha256(content).hexdigest(),
            "nbytes": len(content),
            "driver_rows": len(preview["drivers"]),
            "vehicle_rows": len(preview["vehicles"]),
        },
        "silver": {
            "valid_drivers": preview["valid_drivers"],
            "valid_vehicles": preview["valid_vehicles"],
        },
        "gold": {"drivers": len(drivers), "vehicles": len(vehicles)},
        "checks": checks,
    }


def fleet_quality_checks(session: Session, school_id: str) -> dict:
    checks = [
        check_unique_plates(session, school_id),
        check_expiry_dates(session, school_id),
        check_both_renewal_outcomes(session, school_id),
    ]
    return {"passed": all(item["passed"] for item in checks), "checks": checks}
