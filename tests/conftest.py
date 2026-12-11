import os
from datetime import date
from pathlib import Path

import pytest

os.environ.setdefault("COMPLYDRIVE_REFERENCE_DATE", "2026-11-10")
# Keep unit/integration tests fast — demo tenants are covered in dedicated tests.
os.environ.setdefault("COMPLYDRIVE_SEED_DEMO", "0")


@pytest.fixture
def reference_date() -> date:
    return date(2026, 11, 10)


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Isolated SQLite DB for each test that needs persistence."""
    db_path = tmp_path / "test.db"
    url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("COMPLYDRIVE_DATABASE_URL", url)

    from complydrive.db.session import reset_engine_cache
    from complydrive.api import main as api_main

    reset_engine_cache()
    api_main.reset_api_caches()
    yield url
    api_main.reset_api_caches()
    reset_engine_cache()
