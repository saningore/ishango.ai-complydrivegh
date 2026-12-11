"""Two yards for the first school: two cars each. Other schools add branches the same way."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import DEFAULT_SCHOOL_ID
from complydrive.db.models import Branch, Driver, Vehicle


def list_branches(session: Session, school_id: str) -> list[Branch]:
    return list(
        session.scalars(select(Branch).where(Branch.school_id == school_id).order_by(Branch.name)).all()
    )


def ensure_first_school_layout(session: Session, school_id: str = DEFAULT_SCHOOL_ID) -> None:
    """Give the demo school two branches and a fourth car. Safe to call more than once."""
    if school_id != DEFAULT_SCHOOL_ID:
        return
    existing = {row.branch_id: row for row in list_branches(session, school_id)}
    for branch_id, name in (("branch-1", "Branch 1"), ("branch-2", "Branch 2")):
        if branch_id not in existing:
            session.add(Branch(school_id=school_id, branch_id=branch_id, name=name))
    session.flush()
    if session.scalar(select(Vehicle).where(Vehicle.school_id == school_id, Vehicle.vehicle_id == "veh004")) is None:
        session.add(
            Vehicle(
                school_id=school_id,
                vehicle_id="veh004",
                plate_number="GR-4455-22",
                vehicle_type="Sedan",
                roadworthy_expiry=date(2027, 6, 1),
                insurance_expiry=date(2027, 6, 1),
                branch_id="branch-2",
            )
        )
    assignments = {
        "veh001": "branch-1",
        "veh002": "branch-1",
        "veh003": "branch-2",
        "veh004": "branch-2",
    }
    for vehicle in session.scalars(select(Vehicle).where(Vehicle.school_id == school_id)).all():
        home = assignments.get(vehicle.vehicle_id)
        if home and not vehicle.branch_id:
            vehicle.branch_id = home
    driver_home = {
        "drv001": "branch-1",
        "drv002": "branch-1",
        "drv003": "branch-2",
        "drv004": "branch-2",
        "drv005": "branch-2",
    }
    for driver in session.scalars(select(Driver).where(Driver.school_id == school_id)).all():
        home = driver_home.get(driver.driver_id)
        if home and not driver.branch_id:
            driver.branch_id = home
    session.flush()
