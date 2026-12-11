from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import (
    DATA_RAW,
    DATA_REFERENCE,
    DEFAULT_SCHOOL_ID,
)
from complydrive.db.models import Driver, KnowledgeDocument, RenewalEvent, School, Subscription, Vehicle
from complydrive.utils.time import utc_now


def _parse_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value).strip()[:10], "%Y-%m-%d").date()


def ensure_school(session: Session, school_id: str = DEFAULT_SCHOOL_ID, name: str | None = None) -> School:
    school = session.get(School, school_id)
    if school:
        return school
    school = School(id=school_id, name=name or f"School {school_id}", plan="starter", active=True)
    session.add(school)
    session.flush()
    if not session.scalar(select(Subscription).where(Subscription.school_id == school_id)):
        session.add(
            Subscription(
                school_id=school_id,
                plan="starter",
                amount_ghs=150.0,
                status="trialing",
                provider="paystack_stub",
            )
        )
        session.flush()
    return school


def seed_from_csv(
    session: Session,
    *,
    school_id: str = DEFAULT_SCHOOL_ID,
    raw_dir: Path | None = None,
    force: bool = False,
) -> dict[str, int]:
    """Load OPS tables from CSV fixtures. Skips if drivers already exist unless force=True."""
    raw_dir = raw_dir or DATA_RAW
    ensure_school(session, school_id)

    existing = session.scalar(select(Driver).where(Driver.school_id == school_id).limit(1))
    if existing and not force:
        from sqlalchemy import func

        return {
            "drivers": int(session.scalar(select(func.count()).select_from(Driver).where(Driver.school_id == school_id)) or 0),
            "vehicles": int(session.scalar(select(func.count()).select_from(Vehicle).where(Vehicle.school_id == school_id)) or 0),
            "renewals": int(
                session.scalar(select(func.count()).select_from(RenewalEvent).where(RenewalEvent.school_id == school_id)) or 0
            ),
            "skipped": 1,
        }

    if force:
        for model in (RenewalEvent, Driver, Vehicle):
            for row in session.scalars(select(model).where(model.school_id == school_id)).all():  # type: ignore[attr-defined]
                session.delete(row)
        session.flush()

    drivers = pd.read_csv(raw_dir / "drivers.csv")
    vehicles = pd.read_csv(raw_dir / "vehicles.csv")
    renewals = pd.read_csv(raw_dir / "renewal_history.csv")

    from complydrive.services.quality import validate_ops_frames

    quality = validate_ops_frames(drivers, vehicles, renewals)
    if not quality.ok:
        raise ValueError(f"OPS data quality failed: {quality.errors}")

    for _, row in drivers.iterrows():
        session.add(
            Driver(
                school_id=school_id,
                driver_id=str(row["driver_id"]),
                full_name=str(row["full_name"]),
                phone=str(row["phone"]),
                licence_class=str(row["licence_class"]),
                licence_expiry=_parse_date(row["licence_expiry"]),
            )
        )
    for _, row in vehicles.iterrows():
        session.add(
            Vehicle(
                school_id=school_id,
                vehicle_id=str(row["vehicle_id"]),
                plate_number=str(row["plate_number"]),
                vehicle_type=str(row["vehicle_type"]),
                roadworthy_expiry=_parse_date(row["roadworthy_expiry"]),
                insurance_expiry=_parse_date(row["insurance_expiry"]),
            )
        )
    for _, row in renewals.iterrows():
        session.add(
            RenewalEvent(
                school_id=school_id,
                renewal_id=str(row["renewal_id"]),
                driver_id=str(row["driver_id"]),
                doc_type=str(row["doc_type"]),
                renewed_on=_parse_date(row["renewed_on"]),
                expiry_at_renewal=_parse_date(row["expiry_at_renewal"]),
                days_before_expiry=int(row["days_before_expiry"]),
                was_late=bool(int(row["was_late"])),
                reminders_sent=int(row["reminders_sent"]),
            )
        )
    session.flush()
    return {"drivers": len(drivers), "vehicles": len(vehicles), "renewals": len(renewals), "skipped": 0}


def seed_reference_knowledge(
    session: Session,
    *,
    reference_dir: Path | None = None,
    auto_approve: bool = True,
) -> int:
    """Promote static reference JSON into knowledge_documents for RAG."""
    reference_dir = reference_dir or DATA_REFERENCE
    created = 0
    procedures = json.loads((reference_dir / "procedures.json").read_text(encoding="utf-8"))
    for item in procedures:
        doc_key = f"procedure-{item['doc_type'].lower()}"
        existing = session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == doc_key))
        body = (
            f"{item['title']}\nSteps: " + " → ".join(item["steps"])
            + "\nRequired: " + ", ".join(item["required_documents"])
        )
        if existing:
            existing.body = body
            existing.title = item["title"]
            existing.source_url = item["source_url"]
            if auto_approve:
                existing.status = "approved"
                existing.reviewed_at = utc_now()
                existing.reviewed_by = "bootstrap"
            continue
        session.add(
            KnowledgeDocument(
                doc_key=doc_key,
                source_name="reference/procedures.json",
                source_url=item["source_url"],
                title=item["title"],
                body=body,
                category=item["doc_type"],
                status="approved" if auto_approve else "pending_review",
                reviewed_at=utc_now() if auto_approve else None,
                reviewed_by="bootstrap" if auto_approve else None,
            )
        )
        created += 1

    fees = json.loads((reference_dir / "fee_samples.json").read_text(encoding="utf-8"))
    fee_body = "\n".join(
        f"{f['label']}: GH₵{f['amount_ghs_min']}-{f['amount_ghs_max']} ({f['note']})" for f in fees
    )
    fee_key = "fees-sample"
    if not session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == fee_key)):
        session.add(
            KnowledgeDocument(
                doc_key=fee_key,
                source_name="reference/fee_samples.json",
                source_url="https://dvla.gov.gh/",
                title="Indicative Ghana transport compliance fees",
                body=fee_body,
                category="FEES",
                status="approved" if auto_approve else "pending_review",
                reviewed_at=utc_now() if auto_approve else None,
                reviewed_by="bootstrap" if auto_approve else None,
            )
        )
        created += 1

    insurance = json.loads((reference_dir / "insurance_comparison_sample.json").read_text(encoding="utf-8"))
    ins_body = "\n".join(
        f"{r['provider_sample']}: {r['cover_type']} ~GH₵{r['indicative_premium_ghs']} ({r['note']})"
        for r in insurance
    )
    ins_key = "insurance-sample"
    if not session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == ins_key)):
        session.add(
            KnowledgeDocument(
                doc_key=ins_key,
                source_name="reference/insurance_comparison_sample.json",
                source_url="https://www.nicgh.org/",
                title="Sample motor insurance comparison",
                body=ins_body,
                category="INSURANCE",
                status="approved" if auto_approve else "pending_review",
                reviewed_at=utc_now() if auto_approve else None,
                reviewed_by="bootstrap" if auto_approve else None,
            )
        )
        created += 1

    session.flush()
    return created


def bootstrap_database(session: Session, school_id: str = DEFAULT_SCHOOL_ID) -> dict:
    from complydrive.config import SEED_DEMO_TENANTS
    from complydrive.services.identity import ensure_super_admin

    # Demo CSV fixtures only for the default school; new tenants start empty unless seeded.
    if school_id == DEFAULT_SCHOOL_ID:
        school = ensure_school(session, school_id=school_id, name="San Drive Academy")
        if school.name.startswith("School "):
            school.name = "San Drive Academy"
        if school.town == "":
            school.town = "Accra"
            school.listed = True
        ops = seed_from_csv(session, school_id=school_id)
        from complydrive.services.branches import ensure_first_school_layout

        ensure_first_school_layout(session, school_id)
    else:
        ensure_school(session, school_id=school_id)
        ops = {"drivers": 0, "vehicles": 0, "renewals": 0, "skipped": 1}
    knowledge = seed_reference_knowledge(session)
    super_user = ensure_super_admin(session)
    demo = None
    if SEED_DEMO_TENANTS and school_id == DEFAULT_SCHOOL_ID:
        from complydrive.db.seed_tenants import seed_demo_tenants

        demo = seed_demo_tenants(session)
    return {
        "ops": ops,
        "knowledge_created": knowledge,
        "super_admin": super_user.email,
        "demo_tenants": demo,
    }
