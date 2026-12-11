"""One payload the phone can keep and use without a network.

The pack holds this school's fleet, the calendar risk inputs, and only those
knowledge extracts a person has approved for citation. Sample files and
unreviewed pages stay on the server.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from complydrive.config import DISCLAIMER, DUE_SOON_DAYS, REMINDER_OFFSET_DAYS
from complydrive.db.models import Vehicle
from complydrive.knowledge.retrieval import list_citable
from complydrive.ml.policy import score_open_days
from complydrive.services.compliance_score import compute_compliance_score
from complydrive.services.reports import build_weekly_digest
from complydrive.store.compliance_store import ComplianceStore

EXCERPT_LIMIT = 12_000


def build_offline_pack(store: ComplianceStore) -> dict:
    drivers = []
    for driver in store.list_drivers():
        data = driver.model_dump(mode="json")
        licence = next((doc for doc in driver.documents if doc.doc_type == "LICENCE"), None)
        days = licence.days_until_expiry if licence else 365
        prob, band = score_open_days(days)
        data["risk_score"] = round(prob, 4)
        data["risk_band"] = band
        drivers.append(data)

    vehicles = []
    rows = store.session.scalars(select(Vehicle).where(Vehicle.school_id == store.school_id)).all()
    for row in rows:
        vehicle = store.get_vehicle(row.vehicle_id)
        if vehicle is not None:
            vehicles.append(vehicle.model_dump(mode="json"))

    extracts = []
    for doc in list_citable(store.session, store.today):
        extracts.append(
            {
                "doc_key": doc.doc_key,
                "title": doc.title,
                "source_name": doc.source_name,
                "source_url": doc.source_url,
                "reviewed_by": doc.reviewed_by or "",
                "excerpt": (doc.body or "")[:EXCERPT_LIMIT],
            }
        )

    return {
        "school_id": store.school_id,
        "saved_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "as_of": store.today.isoformat(),
        "disclaimer": DISCLAIMER,
        "due_soon_days": DUE_SOON_DAYS,
        "reminder_offsets": list(REMINDER_OFFSET_DAYS),
        "dashboard": store.dashboard().model_dump(mode="json"),
        "score": compute_compliance_score(store),
        "digest": build_weekly_digest(store),
        "drivers": drivers,
        "vehicles": vehicles,
        "extracts": extracts,
    }
