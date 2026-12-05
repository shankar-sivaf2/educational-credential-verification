"""SQLAlchemy engine, session factory and table creation."""
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import BACKEND_DIR, settings


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (SQLite stores no timezone)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def resolve_sqlite_url(url: str) -> str:
    """Make relative sqlite paths relative to backend/ and create the folder."""
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return url
    path = url[len(prefix):]
    if path in ("", ":memory:"):
        return url
    p = Path(path)
    if not p.is_absolute():
        p = (BACKEND_DIR / p).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    return f"{prefix}{p.as_posix()}"


def make_engine(url: str):
    url = resolve_sqlite_url(url)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args, future=True)


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from app import models  # noqa: F401  (registers the tables)

    Base.metadata.create_all(bind=engine)
    upgrade_schema(engine)


def upgrade_schema(bind) -> None:
    """Backward-compatible upgrade for databases created before percentage existed.

    create_all() never alters an existing table, so missing columns are added here.
    Existing rows keep working: they get schema_version 'ecv-cert/1' and no percentage,
    which means their stored commitments still verify exactly as before.
    """
    inspector = inspect(bind)
    if not inspector.has_table("certificates"):
        return
    existing = {col["name"] for col in inspector.get_columns("certificates")}
    statements = []
    if "percentage" not in existing:
        statements.append("ALTER TABLE certificates ADD COLUMN percentage VARCHAR(6)")
    if "schema_version" not in existing:
        statements.append(
            "ALTER TABLE certificates ADD COLUMN schema_version VARCHAR(16) "
            "NOT NULL DEFAULT 'ecv-cert/1'"
        )
    if statements:
        with bind.begin() as conn:
            for statement in statements:
                conn.execute(text(statement))
