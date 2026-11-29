"""SQLAlchemy engine, sessions and migrations (PostgreSQL or built-in SQLite)."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .config import get_database_url

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def make_engine(url: str | None = None) -> Engine:
    url = url or get_database_url()
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
    engine = create_engine(url, connect_args={"timeout": 30, "check_same_thread": False})

    @event.listens_for(engine, "connect")
    def configure(connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")

    return engine


def insert_for(session: Session):
    """The dialect's INSERT, which supports ON CONFLICT DO NOTHING."""
    return sqlite_insert if session.get_bind().dialect.name == "sqlite" else postgres_insert


def alembic_config(url: str | None = None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = url
    return config


def upgrade_database(url: str | None = None) -> None:
    """Apply all pending migrations. Safe to run repeatedly."""
    command.upgrade(alembic_config(url), "head")


def make_session(engine: Engine) -> Session:
    return Session(engine, expire_on_commit=False)
