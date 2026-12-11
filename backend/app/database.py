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


def migrate_super_admin_index(target_engine=engine) -> None:
    """Enforce at most one active administrator without changing account data."""
    inspector = inspect(target_engine)
    if not inspector.has_table("users"):
        return

    if target_engine.dialect.name != "sqlite":
        return

    with target_engine.connect() as connection:
        duplicate = connection.execute(
            text(
                "SELECT organization_id FROM users "
                "WHERE role = 'admin' AND is_active = 1 "
                "GROUP BY organization_id HAVING COUNT(*) > 1 LIMIT 1"
            )
        ).first()

    if duplicate is not None:
        raise RuntimeError(
            "Multiple active administrators exist in a workspace. "
            "Resolve the administrator accounts before starting the API."
        )

    with target_engine.begin() as connection:
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_users_one_active_admin_per_org "
                "ON users (organization_id) "
                "WHERE role = 'admin' AND is_active = 1"
            )
        )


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
