import uuid

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from startup_signal.companies import add_company, get_company, resolve_company
from startup_signal.db import alembic_config, make_engine, make_session
from startup_signal.models import Company, CompanyAlias


def test_application_connects_to_the_database(engine):
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT 1")) == 1
        if engine.dialect.name == "postgresql":
            assert conn.scalar(text("SELECT current_database()")).endswith("_test")


def test_migrations_create_tables_and_are_reversible(database_url, engine):
    config = alembic_config(database_url)
    try:
        command.downgrade(config, "base")
        assert "companies" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        assert {"companies", "company_aliases", "posts", "company_daily_metrics", "signals"} <= set(
            inspect(engine).get_table_names()
        )
        command.check(config)  # fails if models and migrations have drifted
    finally:
        command.upgrade(config, "head")


def test_company_can_be_inserted_and_retrieved(session, engine):
    add_company(session, "novaai", "NovaAI", ["Nova AI"], "novaai.com", "AI software")
    session.commit()

    with make_session(engine) as fresh:  # prove it was persisted, not just cached
        company = get_company(fresh, "novaai")
        assert isinstance(company.id, uuid.UUID)
        assert company.canonical_name == "NovaAI"
        assert company.website_domain == "novaai.com"
        assert company.is_active
        assert company.created_at.tzinfo is not None


def test_alias_resolution(session):
    add_company(session, "novaai", "NovaAI", ["Nova AI", "novaai.com"])
    for mention in ("nova-ai", "NOVA AI", "NovaAI.com"):
        company, _ = resolve_company(session, mention)
        assert company.slug == "novaai"
    assert resolve_company(session, "Unknown Co") == (None, None)


def test_adding_a_company_twice_is_safe(session):
    add_company(session, "novaai", "NovaAI", ["Nova AI"])
    add_company(session, "novaai", "NovaAI", ["Nova AI"])
    assert session.scalar(select(func.count()).select_from(Company)) == 1
    assert session.scalar(select(func.count()).select_from(CompanyAlias)) == 1


def test_shared_alias_is_ambiguous_not_reassigned(session):
    add_company(session, "orbitrobotics", "Orbit Robotics", ["Orbit"])
    add_company(session, "orbithq", "Orbit HQ", ["Orbit"])
    assert resolve_company(session, "Orbit") == (None, None)
    assert resolve_company(session, "Orbit Robotics")[0].slug == "orbitrobotics"
    assert len(get_company(session, "orbitrobotics").aliases) == 2


def test_duplicate_slug_is_rejected(session):
    add_company(session, "novaai", "NovaAI", [])
    session.add(Company(slug="novaai", canonical_name="Impostor"))
    with pytest.raises(IntegrityError, match=r"uq_companies_slug|companies\.slug"):
        session.flush()


def test_duplicate_alias_for_one_company_is_rejected(session):
    company = add_company(session, "novaai", "NovaAI", [])
    session.add(CompanyAlias(company_id=company.id, alias="nova-ai", normalized_alias="novaai"))
    with pytest.raises(IntegrityError, match=r"uq_company_aliases|company_aliases\.company_id"):
        session.flush()


def test_alias_requires_an_existing_company(session):
    session.add(CompanyAlias(company_id=uuid.uuid4(), alias="x", normalized_alias="x"))
    with pytest.raises(IntegrityError, match=r"fk_company_aliases|FOREIGN KEY"):
        session.flush()


def test_unreachable_database_fails_fast():
    engine = make_engine("postgresql+psycopg://nobody:nothing@127.0.0.1:1/none")
    with pytest.raises(Exception, match="(?i)connect"):
        engine.connect()
