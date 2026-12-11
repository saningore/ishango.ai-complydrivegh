from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

PHONE_RE = re.compile(r"^233\d{9}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class QualityReport:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "errors": self.errors, "warnings": self.warnings}


def validate_ops_frames(
    drivers: pd.DataFrame,
    vehicles: pd.DataFrame,
    renewals: pd.DataFrame,
) -> QualityReport:
    report = QualityReport(ok=True)

    for col in ("driver_id", "full_name", "phone", "licence_class", "licence_expiry"):
        if col not in drivers.columns:
            report.errors.append(f"drivers missing column: {col}")
    for col in ("vehicle_id", "plate_number", "vehicle_type", "roadworthy_expiry", "insurance_expiry"):
        if col not in vehicles.columns:
            report.errors.append(f"vehicles missing column: {col}")
    for col in ("renewal_id", "driver_id", "doc_type", "renewed_on", "was_late", "days_before_expiry"):
        if col not in renewals.columns:
            report.errors.append(f"renewals missing column: {col}")
    if report.errors:
        report.ok = False
        return report

    if drivers["driver_id"].duplicated().any():
        report.errors.append("duplicate driver_id in drivers.csv")
    if vehicles["vehicle_id"].duplicated().any():
        report.errors.append("duplicate vehicle_id in vehicles.csv")
    if renewals["renewal_id"].duplicated().any():
        report.errors.append("duplicate renewal_id in renewal_history.csv")

    for _, row in drivers.iterrows():
        phone = str(row["phone"])
        if not PHONE_RE.match(phone):
            report.warnings.append(f"phone format unusual for {row['driver_id']}: {phone}")
        if not DATE_RE.match(str(row["licence_expiry"])[:10]):
            report.errors.append(f"bad licence_expiry for {row['driver_id']}")

    known_drivers = set(drivers["driver_id"].astype(str))
    orphan = set(renewals["driver_id"].astype(str)) - known_drivers
    if orphan:
        report.errors.append(f"renewals reference unknown drivers: {sorted(orphan)[:5]}")

    if renewals["was_late"].nunique() < 2:
        report.warnings.append("renewals have a single class for was_late — ML evaluation may be weak")

    report.ok = len(report.errors) == 0
    return report
