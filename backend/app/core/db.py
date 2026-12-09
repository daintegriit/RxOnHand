"""Database engine and schema gate.

The schema is owned by Alembic, not by the application. `create_all` is gone
from every path that touches a real database: it silently produces whatever the
models happen to say today, which is how "delete the database and reseed"
became the upgrade procedure. Tests still build their schema directly from the
metadata, which is correct — a test database is disposable by definition.
"""

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import inspect
from sqlmodel import Session, create_engine

from app.core.config import settings

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = BACKEND_ROOT / "alembic.ini"

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, echo=False, connect_args=connect_args)


class SchemaOutOfDate(RuntimeError):
    """The database is not at the migration head. Refuse to run rather than guess."""


def current_revision() -> str | None:
    from alembic.runtime.migration import MigrationContext

    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def head_revision() -> str | None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    # script_location in alembic.ini is relative, and Alembic resolves it
    # against the working directory. Pin it to the absolute path so this works
    # regardless of where the process was started from.
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    return ScriptDirectory.from_config(config).get_current_head()


def ensure_schema() -> None:
    """Fail fast when the database doesn't match the migrations.

    Called at API startup and before seeding. Booting against a stale schema
    produces errors far from their cause - a missing column surfaces as a 500
    on an unrelated endpoint hours later.
    """
    head = head_revision()
    if head is None:
        raise SchemaOutOfDate(
            "No migrations exist yet. Generate the baseline with:\n"
            "    make migration m='baseline'\n"
            "then apply it with:  make migrate"
        )

    current = current_revision()
    if current is None:
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        detail = (
            "The database is empty."
            if not tables
            else f"The database has {len(tables)} tables but no migration history."
        )
        raise SchemaOutOfDate(f"{detail} Apply migrations with:  make migrate")

    if current != head:
        raise SchemaOutOfDate(
            f"Database is at revision {current}, migrations are at {head}. "
            "Apply them with:  make migrate"
        )


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
