"""Morning yard gate: a car or instructor that is illegal does not take a lesson."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import Driver, EnforcementNotice, LessonAssignment, School, Vehicle
from complydrive.domain.status import document_status


def _norm(plate: str) -> str:
    return "".join(ch for ch in (plate or "").upper() if ch.isalnum())


def open_notices(session: Session, school_id: str) -> list[EnforcementNotice]:
    return list(
        session.scalars(
            select(EnforcementNotice).where(
                EnforcementNotice.school_id == school_id,
                EnforcementNotice.status == "open",
            )
        ).all()
    )


def _notice_blocks(notices: list[EnforcementNotice], vehicle: Vehicle) -> list[str]:
    plate = _norm(vehicle.plate_number)
    reasons = []
    for notice in notices:
        if notice.vehicle_id == vehicle.vehicle_id or (notice.plate and _norm(notice.plate) == plate):
            reasons.append(
                f"Open police notice on {vehicle.plate_number}, pay by {notice.pay_by.isoformat()}"
            )
    return reasons


def _next_birthday(born: date, today: date) -> date:
    try:
        this_year = born.replace(year=today.year)
    except ValueError:
        this_year = date(today.year, 2, 28)
    if this_year < today:
        try:
            return born.replace(year=today.year + 1)
        except ValueError:
            return date(today.year + 1, 2, 28)
    return this_year


def yard_gate(session: Session, school_id: str, today: date) -> dict:
    notices = open_notices(session, school_id)
    vehicles = []
    for vehicle in session.scalars(select(Vehicle).where(Vehicle.school_id == school_id)).all():
        blocks: list[str] = []
        warnings: list[str] = []
        for label, expiry in (
            ("Roadworthy", vehicle.roadworthy_expiry),
            ("Insurance", vehicle.insurance_expiry),
        ):
            status = document_status(expiry, today)
            if status == "OVERDUE":
                blocks.append(f"{label} expired {expiry.isoformat()}")
            elif status == "DUE_SOON":
                warnings.append(f"{label} due {expiry.isoformat()}")
        blocks.extend(_notice_blocks(notices, vehicle))
        vehicles.append(
            {
                "vehicle_id": vehicle.vehicle_id,
                "plate_number": vehicle.plate_number,
                "branch_id": vehicle.branch_id,
                "may_leave": not blocks,
                "blocks": blocks,
                "warnings": warnings,
            }
        )
    instructors = []
    for driver in session.scalars(select(Driver).where(Driver.school_id == school_id)).all():
        status = document_status(driver.licence_expiry, today)
        blocks = []
        warnings = []
        if status == "OVERDUE":
            blocks.append(f"Licence expired {driver.licence_expiry.isoformat()}")
        elif status == "DUE_SOON":
            warnings.append(f"Licence due {driver.licence_expiry.isoformat()}")
        if driver.date_of_birth is not None:
            birthday = _next_birthday(driver.date_of_birth, today)
            same_day = (
                driver.licence_expiry.month == driver.date_of_birth.month
                and driver.licence_expiry.day == driver.date_of_birth.day
            )
            if not same_day:
                warnings.append(
                    f"Next birthday {birthday.isoformat()}. "
                    f"This licence expires {driver.licence_expiry.isoformat()}."
                )
        instructors.append(
            {
                "driver_id": driver.driver_id,
                "full_name": driver.full_name,
                "branch_id": driver.branch_id,
                "phone": driver.phone,
                "may_teach": not blocks,
                "blocks": blocks,
                "warnings": warnings,
            }
        )
    ready = sum(1 for row in vehicles if row["may_leave"])
    held = len(vehicles) - ready
    text = _yard_text(vehicles, instructors, ready, held)
    return {
        "school_id": school_id,
        "today": today.isoformat(),
        "vehicles_ready": ready,
        "vehicles_held": held,
        "vehicles": vehicles,
        "instructors": instructors,
        "text": text,
        "checks": _checks(vehicles),
    }


def _checks(vehicles: list[dict]) -> list[dict]:
    insurance_attention = any(
        any(line.startswith("Insurance") for line in row["blocks"] + row["warnings"]) for row in vehicles
    )
    return [
        {
            "code": "*920*57#",
            "show": insurance_attention or not vehicles,
            "why": "NIC policy check. Use it before a car with insurance due or expired leaves the yard.",
        },
        {
            "code": "*220#",
            "show": True,
            "why": "Traffitech check. An unpaid fine can block a DVLA licence, transfer, or roadworthy inspection.",
        },
    ]


def _yard_text(vehicles: list[dict], instructors: list[dict], ready: int, held: int) -> str:
    lines = [f"Yard gate: {ready} car(s) may leave, {held} held."]
    for row in vehicles:
        if row["may_leave"]:
            extra = f" ({'; '.join(row['warnings'])})" if row["warnings"] else ""
            lines.append(f"LEAVE {row['plate_number']}{extra}")
        else:
            lines.append(f"HOLD {row['plate_number']}: {'; '.join(row['blocks'])}")
    for row in instructors:
        if not row["may_teach"]:
            lines.append(f"HOLD instructor {row['full_name']}: {'; '.join(row['blocks'])}")
    return "\n".join(lines)


def assign_lesson(
    session: Session,
    *,
    school_id: str,
    vehicle_id: str,
    driver_id: str,
    student_name: str,
    scheduled_for: date,
) -> LessonAssignment:
    gate = yard_gate(session, school_id, scheduled_for)
    vehicle = next((row for row in gate["vehicles"] if row["vehicle_id"] == vehicle_id), None)
    instructor = next((row for row in gate["instructors"] if row["driver_id"] == driver_id), None)
    if vehicle is None:
        raise KeyError(f"Vehicle not found: {vehicle_id}")
    if instructor is None:
        raise KeyError(f"Driver not found: {driver_id}")
    reasons = vehicle["blocks"] + instructor["blocks"]
    if reasons:
        raise ValueError("This lesson stays in the yard. " + " ".join(reasons))
    warning = "; ".join(vehicle["warnings"] + instructor["warnings"])
    row = LessonAssignment(
        school_id=school_id,
        vehicle_id=vehicle_id,
        driver_id=driver_id,
        student_name=student_name.strip(),
        scheduled_for=scheduled_for,
        status="scheduled",
        warning=warning,
    )
    session.add(row)
    session.flush()
    return row


def school_display_name(session: Session, school_id: str) -> str:
    school = session.get(School, school_id)
    return school.name if school else school_id
