from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent.parent

DATA_DIR = Path(os.environ.get("COMPLYDRIVE_DATA_DIR", str(PROJECT_ROOT / "data")))
DATA_RAW = DATA_DIR / "raw"
DATA_REFERENCE = DATA_DIR / "reference"
DATA_KNOWLEDGE = DATA_DIR / "knowledge"
MODEL_DIR = DATA_DIR / "models"

DUE_SOON_DAYS = int(os.environ.get("COMPLYDRIVE_DUE_SOON_DAYS", "30"))
DEFAULT_SCHOOL_ID = os.environ.get("COMPLYDRIVE_SCHOOL_ID", "san-drive-accra-01")
SCHOOL_ID = DEFAULT_SCHOOL_ID

REMINDER_OFFSET_DAYS = (30, 14, 7)
BASELINE_NAME = "baseline_reminder_rule"
MODEL_VERSION = "complydrive-risk-v2"
APP_VERSION = "0.5.0"

APP_ENV = os.environ.get("COMPLYDRIVE_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV == "production"

# When set, mutating/sensitive routes require header X-API-Key matching this value
# (or a per-school key stored as sha256 hash on schools.api_key_hash).
API_KEY = os.environ.get("COMPLYDRIVE_API_KEY", "").strip()
_auth_default = "0" if IS_PRODUCTION else "1"
AUTH_DISABLED = os.environ.get("COMPLYDRIVE_AUTH_DISABLED", _auth_default).strip() in {"1", "true", "True"}

# Platform super admin (seeded on bootstrap)
SUPER_EMAIL = os.environ.get("COMPLYDRIVE_SUPER_EMAIL", "admin@complydrive.local").strip().lower()
SUPER_PASSWORD = os.environ.get("COMPLYDRIVE_SUPER_PASSWORD", "ChangeMe123!")
SUPER_NAME = os.environ.get("COMPLYDRIVE_SUPER_NAME", "ComplyDrive Admin")

SESSION_COOKIE = "complydrive_session"
SESSION_DAYS = int(os.environ.get("COMPLYDRIVE_SESSION_DAYS", "14"))
INVITE_DAYS = int(os.environ.get("COMPLYDRIVE_INVITE_DAYS", "7"))
COOKIE_SECURE = os.environ.get("COMPLYDRIVE_COOKIE_SECURE", "1" if IS_PRODUCTION else "0").strip() in {
    "1",
    "true",
    "True",
}
COOKIE_SAMESITE = os.environ.get("COMPLYDRIVE_COOKIE_SAMESITE", "lax").strip().lower() or "lax"

# Gradio is the lab UI. The school app does not need it, and it is too heavy for a free web instance.
_gradio_default = "0" if IS_PRODUCTION else "1"
GRADIO_ENABLED = os.environ.get("COMPLYDRIVE_GRADIO", _gradio_default).strip() in {"1", "true", "True"}

# Seed MST + peer schools on bootstrap (disable in locked-down prod with COMPLYDRIVE_SEED_DEMO=0)
SEED_DEMO_TENANTS = os.environ.get("COMPLYDRIVE_SEED_DEMO", "0" if IS_PRODUCTION else "1").strip() in {
    "1",
    "true",
    "True",
}

CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get("COMPLYDRIVE_CORS_ORIGINS", "*" if not IS_PRODUCTION else "").split(",")
    if o.strip()
]
LOGIN_RATE_LIMIT = int(os.environ.get("COMPLYDRIVE_LOGIN_RATE_LIMIT", "20"))
LOGIN_RATE_WINDOW_SEC = int(os.environ.get("COMPLYDRIVE_LOGIN_RATE_WINDOW_SEC", "300"))

ALL_MODULES = (
    "drivers",
    "vehicles",
    "renewals",
    "reminders",
    "team",
    "billing",
    "assistant",
    "audit",
)
ORG_ADMIN_MODULES = ALL_MODULES
ACTIVE_SUB_STATUSES = frozenset({"active", "trialing"})

DISCLAIMER = (
    "Indicative information only. Verify fees and procedures with DVLA, NRSA, and licensed insurers. "
    "This is not legal or insurance advice. Only human-approved knowledge documents may be treated as "
    "curated guidance inside ComplyDrive."
)


def get_database_url() -> str:
    """SQLite by default. A pasted Supabase URI (postgresql://...) uses psycopg 3."""
    raw = os.environ.get(
        "COMPLYDRIVE_DATABASE_URL",
        f"sqlite:///{(DATA_DIR / 'complydrive.db').as_posix()}",
    )
    if raw.startswith("postgres://"):
        raw = "postgresql+psycopg://" + raw[len("postgres://") :]
    elif raw.startswith("postgresql://"):
        raw = "postgresql+psycopg://" + raw[len("postgresql://") :]
    if "supabase.co" in raw and "sslmode=" not in raw:
        raw = f"{raw}{'&' if '?' in raw else '?'}sslmode=require"
    return raw


_WEAK_SUPER_PASSWORDS = frozenset({"ChangeMe123!", "SchoolAdmin1!"})


def assert_production_secrets() -> None:
    """Stop a public boot that is still using a password from the README."""
    env = os.environ.get("COMPLYDRIVE_ENV", "development").strip().lower()
    if env != "production":
        return
    if os.environ.get("COMPLYDRIVE_AUTH_DISABLED", "0").strip() in {"1", "true", "True"}:
        raise RuntimeError("COMPLYDRIVE_AUTH_DISABLED must be 0 in production.")
    password = os.environ.get("COMPLYDRIVE_SUPER_PASSWORD", "")
    if len(password) < 12 or password in _WEAK_SUPER_PASSWORDS:
        raise RuntimeError(
            "Set COMPLYDRIVE_SUPER_PASSWORD to a unique password of at least 12 characters before production boot."
        )


def reference_today() -> date:
    raw = os.environ.get("COMPLYDRIVE_REFERENCE_DATE")
    if raw:
        return datetime.strptime(raw[:10], "%Y-%m-%d").date()
    return date.today()
