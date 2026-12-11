from __future__ import annotations

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool
from .config import DATABASE_URL


class Base(DeclarativeBase):
    pass


def _engine_options(url: str) -> dict:
    if url.startswith("sqlite"):
        options = {"connect_args": {"check_same_thread": False}}
        if url in {"sqlite://", "sqlite:///:memory:"}:
            options["poolclass"] = StaticPool
        return options
    return {"pool_pre_ping": True}


engine = create_engine(DATABASE_URL, **_engine_options(DATABASE_URL))
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def migrate_recovery_email_schema(target_engine=engine) -> None:
    """Apply additive recovery-email columns to databases created before this feature."""
    inspector = inspect(target_engine)
    if not inspector.has_table("users"):
        return

    columns = {column["name"] for column in inspector.get_columns("users")}
    statements = []
    if "recovery_email" not in columns:
        statements.append(
            "ALTER TABLE users ADD COLUMN recovery_email VARCHAR(320)"
        )
    if "recovery_email_verified" not in columns:
        statements.append(
            "ALTER TABLE users ADD COLUMN recovery_email_verified "
            "BOOLEAN NOT NULL DEFAULT FALSE"
        )

    if statements:
        with target_engine.begin() as connection:
            for statement in statements:
                connection.execute(text(statement))


if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
