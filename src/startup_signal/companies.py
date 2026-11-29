"""Company registry and conservative exact alias resolution."""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Company, CompanyAlias


def normalize_name(value: str) -> str:
    """Normalize a company mention for conservative exact alias matching."""
    return re.sub(r"[^a-z0-9]", "", value.lower())


def add_company(session: Session, slug: str, name: str, aliases: list[str],
                domain: str = "", sector: str = "") -> Company:
    """Create or update a company by slug and add any new aliases.

    Does not commit: the caller owns the transaction.
    """
    company = get_company(session, slug)
    if company is None:
        company = Company(slug=slug)
        session.add(company)
    company.canonical_name = name
    company.website_domain = domain or None
    company.sector = sector or None

    known = {a.normalized_alias for a in company.aliases}
    for alias in [name, *aliases]:  # canonical name wins over variants
        normalized = normalize_name(alias)
        if normalized and normalized not in known:
            company.aliases.append(CompanyAlias(alias=alias, normalized_alias=normalized))
            known.add(normalized)
    session.flush()
    return company


def clean_domain(value: str) -> str:
    """'https://www.Example.com/about' -> 'example.com'"""
    value = re.sub(r"^[a-z]+://", "", value.strip().lower())
    return re.split(r"[/?#]", value)[0].removeprefix("www.")


def get_company(session: Session, slug: str) -> Company | None:
    return session.scalar(select(Company).where(Company.slug == slug))


def find_candidates(session: Session, mention: str) -> list[tuple[Company, str]]:
    """Every active company with an alias matching the normalized mention."""
    rows = session.execute(
        select(Company, CompanyAlias.alias)
        .join(CompanyAlias)
        .where(CompanyAlias.normalized_alias == normalize_name(mention), Company.is_active)
        .order_by(Company.slug)
    )
    return [(company, alias) for company, alias in rows]


def resolve_company(session: Session, mention: str) -> tuple[Company | None, str | None]:
    """Return (company, alias) only when exactly one company matches.

    Unknown and ambiguous mentions both return (None, None); we never guess.
    """
    candidates = find_candidates(session, mention)
    return candidates[0] if len(candidates) == 1 else (None, None)
