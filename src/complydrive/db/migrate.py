from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from complydrive.db.models import Base


def ensure_schema(engine: Engine) -> None:
    """Create missing tables and add newly introduced columns on SQLite."""
    Base.metadata.create_all(engine)
    if not engine.url.get_backend_name().startswith("sqlite"):
        return

    desired: dict[str, dict[str, str]] = {
        "schools": {
            "api_key_hash": "VARCHAR(128)",
            "town": "VARCHAR(128) DEFAULT ''",
            "whatsapp": "VARCHAR(32) DEFAULT ''",
            "momo_number": "VARCHAR(32) DEFAULT ''",
            "listed": "BOOLEAN DEFAULT 0",
        },
        "drivers": {
            "date_of_birth": "DATE",
            "branch_id": "VARCHAR(64) DEFAULT ''",
        },
        "vehicles": {
            "branch_id": "VARCHAR(64) DEFAULT ''",
        },
        "renewal_bookings": {
            "momo_reference": "VARCHAR(64) DEFAULT ''",
        },
        "knowledge_documents": {
            "authority": "VARCHAR(32) DEFAULT 'fixture'",
            "content_hash": "VARCHAR(64) DEFAULT ''",
            "quality_ok": "BOOLEAN DEFAULT 0",
            "fetch_status": "VARCHAR(32) DEFAULT 'fixture'",
            "quality_notes": "TEXT DEFAULT ''",
            "stale_after_days": "INTEGER DEFAULT 180",
            "claim_types": "VARCHAR(128) DEFAULT ''",
        },
        "audit_events": {},  # created via create_all
        "users": {},
        "memberships": {},
        "invites": {},
        "auth_sessions": {},
    }

    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in desired.items():
            if table not in insp.get_table_names():
                continue
            existing = {c["name"] for c in insp.get_columns(table)}
            for col, col_type in cols.items():
                if col not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
