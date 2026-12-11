from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from complydrive.db.bootstrap import seed_from_csv


def import_school_csv(session: Session, school_id: str, raw_dir: Path, replace: bool = False) -> dict:
    """Import drivers/vehicles/renewals CSV bundle for a tenant school."""
    return seed_from_csv(session, school_id=school_id, raw_dir=raw_dir, force=replace)
