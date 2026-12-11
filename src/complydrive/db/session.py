from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from complydrive.config import get_database_url
from complydrive.db.migrate import ensure_schema

_engines: dict[str, Engine] = {}
_factories: dict[str, sessionmaker[Session]] = {}


def get_engine(url: str | None = None) -> Engine:
    db_url = url or get_database_url()
    if db_url in _engines:
        return _engines[db_url]
    connect_args: dict = {}
    engine_kwargs: dict = {"future": True}
    if db_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    else:
        # Supabase closes idle clients. Ping before reuse, and skip prepared
        # statements so the transaction pooler (port 6543) accepts the session.
        engine_kwargs["pool_pre_ping"] = True
        engine_kwargs["pool_recycle"] = 300
        # Supabase free tier allows few clients. One school app does not need a large pool.
        engine_kwargs["pool_size"] = 2
        engine_kwargs["max_overflow"] = 0
        if "+psycopg://" in db_url:
            connect_args["prepare_threshold"] = None
    engine = create_engine(db_url, connect_args=connect_args, **engine_kwargs)
    if db_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _connection_record):  # noqa: ANN001
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    _engines[db_url] = engine
    return engine


def init_db(url: str | None = None) -> Engine:
    engine = get_engine(url)
    ensure_schema(engine)
    return engine


def get_session_factory(url: str | None = None) -> sessionmaker[Session]:
    db_url = url or get_database_url()
    if db_url not in _factories:
        engine = init_db(db_url)
        _factories[db_url] = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    else:
        init_db(db_url)
    return _factories[db_url]


def reset_engine_cache() -> None:
    """Used by tests to isolate temporary databases."""
    for engine in _engines.values():
        engine.dispose()
    _engines.clear()
    _factories.clear()
