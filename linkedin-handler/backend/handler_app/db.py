"""SQLAlchemy 2.x database setup for the local desktop store."""

from __future__ import annotations

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from handler_app.config import get_desktop_settings


class Base(DeclarativeBase):
    """Declarative base for LinkedIn Handler desktop persistence."""


def build_desktop_engine(database_url: str) -> Engine:
    sa_url = make_url(database_url)
    is_sqlite = sa_url.get_backend_name() == "sqlite"
    connect_args: dict[str, object] = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(
        sa_url,
        connect_args=connect_args,
        pool_pre_ping=not is_sqlite,
    )
    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()
    return engine


@lru_cache
def get_engine() -> Engine:
    settings = get_desktop_settings()
    return build_desktop_engine(settings.resolved_database_url)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def _apply_sqlite_column_migrations(engine: Engine) -> None:
    """Safely add newly introduced columns on existing local SQLite databases."""
    if engine.dialect.name != "sqlite":
        return
    migrations: list[tuple[str, str, str]] = [
        ("automation_settings", "onboarding_completed", "BOOLEAN NOT NULL DEFAULT 0"),
        ("post_records", "ambiguous_outcome", "BOOLEAN NOT NULL DEFAULT 0"),
    ]
    with engine.begin() as conn:
        for table_name, col_name, col_ddl in migrations:
            rows = conn.exec_driver_sql(f"PRAGMA table_info({table_name})").fetchall()
            existing_cols = {row[1] for row in rows}
            if rows and col_name not in existing_cols:
                conn.exec_driver_sql(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}")


def init_db(engine: Engine | None = None) -> None:
    import handler_app.models  # noqa: F401

    target_engine = engine or get_engine()
    Base.metadata.create_all(bind=target_engine)
    _apply_sqlite_column_migrations(target_engine)


def get_db() -> Generator[Session]:
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
