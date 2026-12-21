"""SQLAlchemy 2.0 database connection configuration."""

from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Literal

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None

DatabaseStatus = Literal["not_configured", "connected", "unreachable"]


def init_database(settings: Settings | None = None) -> Engine | None:
    """Create the SQLAlchemy engine and session factory if DATABASE_URL is configured."""
    global _engine, _session_factory
    cfg = settings or get_settings()

    if not cfg.database_url:
        _engine = None
        _session_factory = None
        return None

    connect_args: dict[str, object] = {}
    if cfg.database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    _engine = create_engine(
        cfg.database_url,
        echo=cfg.db_echo,
        pool_pre_ping=True,
        future=True,
        connect_args=connect_args,
    )
    _session_factory = sessionmaker(
        bind=_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )
    return _engine


def get_engine() -> Engine | None:
    return _engine


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    if _session_factory is None:
        raise RuntimeError("Database is not configured. Set DATABASE_URL to enable sessions.")
    session = _session_factory()
    try:
        yield session
    finally:
        session.close()


def check_database_status() -> DatabaseStatus:
    """Return honest database connectivity state without leaking credentials."""
    if _engine is None:
        return "not_configured"
    try:
        with _engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "connected"
    except Exception as exc:
        logger.warning("Database health check failed", extra={"error_type": type(exc).__name__})
        return "unreachable"


def dispose_database() -> None:
    """Cleanly close pooled connections on shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
