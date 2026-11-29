"""Tests use a separate database, never your data. SQLite unless TEST_DATABASE_URL is set."""
import os

import pytest
from sqlalchemy import make_url, text

from startup_signal.db import make_engine, make_session, upgrade_database
from startup_signal.models import Base


@pytest.fixture(scope="session")
def database_url(tmp_path_factory):
    explicit = os.environ.get("TEST_DATABASE_URL")
    if not explicit:
        return f"sqlite:///{(tmp_path_factory.mktemp('db') / 'test.db').as_posix()}"
    url = make_url(explicit)
    if url.get_backend_name() == "sqlite":
        return explicit
    if not url.database.endswith("_test"):
        raise RuntimeError("Refusing to run: the test database name must end in '_test'.")
    admin = make_engine(url.set(database="postgres").render_as_string(hide_password=False))
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    return explicit


@pytest.fixture(scope="session")
def engine(database_url):
    upgrade_database(database_url)
    engine = make_engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine):
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    with make_session(engine) as session:
        yield session
