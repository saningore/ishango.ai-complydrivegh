from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import (
    DATA_RAW,
    DATA_REFERENCE,
    DEFAULT_SCHOOL_ID,
    DISCLAIMER,
    reference_today,
)
from complydrive.db.bootstrap import bootstrap_database
from complydrive.db.models import Driver, RenewalEvent, Vehicle
from complydrive.db.session import get_session_factory
from complydrive.domain.models import (
    DashboardSummary,
    DocumentRecord,
    DriverProfile,
    FeeSample,
    InsuranceComparisonRow,
    ProcedureCard,
    VehicleProfile,
)
from complydrive.domain.status import days_until_expiry, document_status


class ComplianceStore:
    """Multi-tenant compliance store backed by SQLAlchemy (SQLite/Postgres)."""

    def __init__(
        self,
        session: Session | None = None,
        *,
        school_id: str = DEFAULT_SCHOOL_ID,
        today: date | None = None,
        database_url: str | None = None,
        raw_dir: Path | None = None,
        reference_dir: Path | None = None,
        bootstrap: bool = True,
    ):
        self.school_id = school_id
        self.today = today or reference_today()
        self.raw_dir = raw_dir or DATA_RAW
        self.reference_dir = reference_dir or DATA_REFERENCE
        self._owns_session = session is None
        if session is None:
            factory = get_session_factory(database_url)
            self.session = factory()
            if bootstrap:
                bootstrap_database(self.session, school_id=school_id)
                self.session.commit()
        else:
            self.session = session
            if bootstrap:
                bootstrap_database(self.session, school_id=school_id)

    def close(self) -> None:
        if self._owns_session:
            self.session.close()

    def _driver_documents(self, driver: Driver) -> list[DocumentRecord]:
        if driver.licence_expiry is None:
            return []
        exp = driver.licence_expiry.isoformat()
        return [
            DocumentRecord(
                doc_id=f"lic-{driver.driver_id}",
                entity_type="driver",
                entity_id=driver.driver_id,
                doc_type="LICENCE",
                expiry_date=exp,
                status=document_status(exp, self.today),
                days_until_expiry=days_until_expiry(exp, self.today),
            )
        ]

    def _vehicle_documents(self, vehicle: Vehicle) -> list[DocumentRecord]:
        docs = []
        for doc_type, exp_date in (
            ("ROADWORTHY", vehicle.roadworthy_expiry),
            ("INSURANCE", vehicle.insurance_expiry),
        ):
            if exp_date is None:
                continue
            exp = exp_date.isoformat()
            docs.append(
                DocumentRecord(
                    doc_id=f"{doc_type.lower()}-{vehicle.vehicle_id}",
                    entity_type="vehicle",
                    entity_id=vehicle.vehicle_id,
                    doc_type=doc_type,
                    expiry_date=exp,
                    status=document_status(exp, self.today),
                    days_until_expiry=days_until_expiry(exp, self.today),
                )
            )
        return docs

    def all_documents(self) -> list[DocumentRecord]:
        docs: list[DocumentRecord] = []
        for driver in self.session.scalars(select(Driver).where(Driver.school_id == self.school_id)).all():
            docs.extend(self._driver_documents(driver))
        for vehicle in self.session.scalars(select(Vehicle).where(Vehicle.school_id == self.school_id)).all():
            docs.extend(self._vehicle_documents(vehicle))
        return docs

    def dashboard(self) -> DashboardSummary:
        from complydrive.services.compliance_score import compute_compliance_score

        docs = self.all_documents()
        score = compute_compliance_score(self)
        return DashboardSummary(
            school_id=self.school_id,
            total_drivers=len(
                list(self.session.scalars(select(Driver).where(Driver.school_id == self.school_id)).all())
            ),
            total_vehicles=len(
                list(self.session.scalars(select(Vehicle).where(Vehicle.school_id == self.school_id)).all())
            ),
            overdue_count=sum(1 for d in docs if d.status == "OVERDUE"),
            due_soon_count=sum(1 for d in docs if d.status == "DUE_SOON"),
            ok_count=sum(1 for d in docs if d.status == "OK"),
            disclaimer=DISCLAIMER,
            compliance_score=score["score"],
            compliance_band=score["band"],
        )

    def overdue_documents(self) -> list[DocumentRecord]:
        return [d for d in self.all_documents() if d.status == "OVERDUE"]

    def due_soon_documents(self) -> list[DocumentRecord]:
        return [d for d in self.all_documents() if d.status == "DUE_SOON"]

    def get_driver(self, driver_id: str) -> DriverProfile | None:
        driver = self.session.scalar(
            select(Driver).where(Driver.school_id == self.school_id, Driver.driver_id == driver_id)
        )
        if not driver:
            return None
        return DriverProfile(
            driver_id=driver.driver_id,
            full_name=driver.full_name,
            phone=driver.phone,
            licence_class=driver.licence_class,
            licence_expiry=driver.licence_expiry.isoformat(),
            documents=self._driver_documents(driver),
            risk_band=driver.risk_band,
            risk_score=driver.risk_score,
        )

    def list_drivers(self) -> list[DriverProfile]:
        return [
            self.get_driver(d.driver_id)  # type: ignore[misc]
            for d in self.session.scalars(select(Driver).where(Driver.school_id == self.school_id)).all()
        ]

    def get_vehicle(self, vehicle_id: str) -> VehicleProfile | None:
        vehicle = self.session.scalar(
            select(Vehicle).where(Vehicle.school_id == self.school_id, Vehicle.vehicle_id == vehicle_id)
        )
        if not vehicle:
            return None
        return VehicleProfile(
            vehicle_id=vehicle.vehicle_id,
            plate_number=vehicle.plate_number,
            vehicle_type=vehicle.vehicle_type,
            roadworthy_expiry=vehicle.roadworthy_expiry.isoformat(),
            insurance_expiry=vehicle.insurance_expiry.isoformat(),
            documents=self._vehicle_documents(vehicle),
        )

    def renewal_history_frame(self) -> pd.DataFrame:
        rows = self.session.scalars(
            select(RenewalEvent).where(RenewalEvent.school_id == self.school_id)
        ).all()
        if not rows:
            # Fallback to CSV if DB empty
            return pd.read_csv(self.raw_dir / "renewal_history.csv")
        return pd.DataFrame(
            [
                {
                    "renewal_id": r.renewal_id,
                    "driver_id": r.driver_id,
                    "doc_type": r.doc_type,
                    "renewed_on": r.renewed_on.isoformat(),
                    "expiry_at_renewal": r.expiry_at_renewal.isoformat(),
                    "days_before_expiry": r.days_before_expiry,
                    "was_late": int(r.was_late),
                    "reminders_sent": r.reminders_sent,
                }
                for r in rows
            ]
        )

    def procedure_card(self, doc_type: str) -> ProcedureCard | None:
        path = self.reference_dir / "procedures.json"
        items = json.loads(path.read_text(encoding="utf-8"))
        for item in items:
            if item["doc_type"] == doc_type:
                item = {**item, "disclaimer": DISCLAIMER}
                return ProcedureCard(**item)
        return None

    def sample_fees(self) -> list[FeeSample]:
        path = self.reference_dir / "fee_samples.json"
        return [FeeSample(**row) for row in json.loads(path.read_text(encoding="utf-8"))]

    def insurance_comparison(self) -> list[InsuranceComparisonRow]:
        path = self.reference_dir / "insurance_comparison_sample.json"
        return [InsuranceComparisonRow(**row) for row in json.loads(path.read_text(encoding="utf-8"))]

    def persist_risk_scores(self, scores: dict[str, tuple[float, str]]) -> int:
        updated = 0
        for driver_id, (score, band) in scores.items():
            driver = self.session.scalar(
                select(Driver).where(Driver.school_id == self.school_id, Driver.driver_id == driver_id)
            )
            if driver:
                driver.risk_score = score
                driver.risk_band = band
                updated += 1
        self.session.flush()
        if self._owns_session:
            self.session.commit()
        return updated
