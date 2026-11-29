"""Local, single-user API. There is NO authentication: do not expose it publicly."""
import re
from collections import Counter, defaultdict
from datetime import timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from .analysis import MODEL_VERSION, analyze_posts
from .companies import add_company, clean_domain, get_company, normalize_name
from .db import make_engine, make_session
from .demo import SOURCE as DEMO_SOURCE
from .demo import clear_demo, seed_demo
from .gdelt import SOURCE as NEWS_SOURCE
from .gdelt import STARTUP_QUERY, ingest_news, search
from .hackernews import ingest_hackernews, rematch
from .signals import detect_signals
from .models import (
    Company, CompanyAlias, ModelPrediction, Post, Signal, SourceCursor, WatchlistEntry,
)

SEVERITY = {"low": 0, "medium": 1, "high": 2}
SYNTHETIC_SOURCES = ("demo", "synthetic-demo")
_PACKAGED = Path(__file__).resolve().parent / "web"  # inside the desktop bundle
WEB_DIST = _PACKAGED if _PACKAGED.is_dir() else Path(__file__).resolve().parents[2] / "web" / "dist"

app = FastAPI(title="Startup Signal Terminal", version="0.4.0")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def require_terminal_header(request: Request, call_next):
    """Other websites cannot send this header cross-origin, so they cannot change data."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-terminal") != "1":
        return JSONResponse({"detail": "Missing X-Terminal header"}, status_code=403)
    return await call_next(request)


@lru_cache
def _engine():
    return make_engine()


def get_session():
    with make_session(_engine()) as session:
        yield session


def _utc(value):
    return value.astimezone(timezone.utc).isoformat() if value else None


def _company_or_404(session: Session, slug: str) -> Company:
    company = get_company(session, slug)
    if company is None:
        raise HTTPException(404, "Company not found")
    return company


def _labels(session: Session, company_id, task: str) -> dict:
    return dict(session.execute(
        select(ModelPrediction.post_id, ModelPrediction.label).join(Post)
        .where(Post.company_id == company_id, ModelPrediction.task == task,
               ModelPrediction.model_version == MODEL_VERSION)).all())


def _activity(session: Session, company: Company, days: int = 30) -> dict:
    """Observed counts and baseline-model distributions for a window ending at the newest post."""
    posts = list(session.scalars(
        select(Post).where(Post.company_id == company.id).order_by(Post.published_at.desc())))
    newest = session.scalar(select(func.max(Post.published_at)))
    end = newest.astimezone(timezone.utc).date() if newest else None
    window = [p for p in posts if (end - p.published_at.astimezone(timezone.utc).date()).days < days]
    by_day = defaultdict(list)
    for post in window:
        by_day[post.published_at.astimezone(timezone.utc).date()].append(post)
    series = []
    if end:
        for offset in range(days - 1, -1, -1):
            day = end - timedelta(days=offset)
            series.append({"date": day.isoformat(), "mentions": len(by_day[day]),
                           "authors": len({(p.source, p.author_id) for p in by_day[day]
                                           if p.author_id})})
    last = sum(point["mentions"] for point in series[-7:])
    previous = sum(point["mentions"] for point in series[-14:-7])
    sentiment, intent = (_labels(session, company.id, t) for t in ("sentiment", "intent"))
    sentiments = Counter(sentiment[p.id] for p in window if p.id in sentiment)
    intents = Counter(intent[p.id] for p in window if p.id in intent)
    total = sum(sentiments.values())
    return {
        "series": series,
        "mentions": len(window),
        "contributors": len({(p.source, p.author_id) for p in window if p.author_id}),
        "mentions_7d": last,
        "change_7d_pct": round(100 * (last - previous) / previous) if previous else None,
        "positive_pct": round(100 * sentiments["positive"] / total) if total else None,
        "purchase_intent": intents["purchase_intent"],
        "developer_interest": intents["developer_interest"],
        "sentiment": sentiments, "intent": intents,
        "sources": Counter(p.source for p in window),
        "recent": [{"id": str(p.id), "source": p.source, "text": p.text, "url": p.url,
                    "published_at": _utc(p.published_at),
                    "sentiment": sentiment.get(p.id), "intent": intent.get(p.id),
                    "match_method": p.match_method} for p in posts[:15]],
    }


def _signals(session: Session, *where, limit: int = 50) -> list[dict]:
    rows = session.execute(
        select(Signal, Company.slug, Company.canonical_name).join(Company).where(*where)
        .order_by(Signal.observed_on.desc(), Signal.score.desc()).limit(limit))
    fields = ("signal_type", "observed_on", "baseline_start", "baseline_end", "score", "severity",
              "confidence", "sample_size", "detector_version", "explanation", "detected_at")
    return [{"id": str(s.id), "slug": slug, "company": name,
             "evidence_count": len(s.evidence), **{f: getattr(s, f) for f in fields}}
            for s, slug, name in rows]


def _summary(session: Session, company: Company) -> dict:
    activity = _activity(session, company)
    keys = ("mentions", "contributors", "mentions_7d", "change_7d_pct", "positive_pct",
            "purchase_intent", "developer_interest", "series", "sources")
    return {"slug": company.slug, "name": company.canonical_name, "sector": company.sector,
            "signal_count": session.scalar(select(func.count()).select_from(Signal)
                                           .where(Signal.company_id == company.id)),
            **{k: activity[k] for k in keys}}


@app.get("/api/overview")
def overview(session: Session = Depends(get_session)):
    sources = dict(session.execute(select(Post.source, func.count()).group_by(Post.source)).all())
    statuses = dict(session.execute(
        select(Post.match_status, func.count()).group_by(Post.match_status)).all())
    return {"sources": sources, "match_status": statuses, "model_version": MODEL_VERSION,
            "latest_post_at": _utc(session.scalar(select(func.max(Post.published_at)))),
            "synthetic": any(s in sources for s in SYNTHETIC_SOURCES)}


@app.get("/api/companies")
def companies(q: str = Query("", max_length=100), session: Session = Depends(get_session)):
    statement = select(Company).where(Company.is_active).order_by(Company.canonical_name)
    if q:
        conditions = [Company.canonical_name.icontains(q, autoescape=True),
                      Company.sector.icontains(q, autoescape=True)]
        if normalize_name(q):
            conditions.append(Company.aliases.any(
                CompanyAlias.normalized_alias.contains(normalize_name(q))))
        statement = statement.where(or_(*conditions))
    return [_summary(session, c) for c in session.scalars(statement.limit(100))]


@app.get("/api/companies/{slug}")
def company_profile(slug: str, session: Session = Depends(get_session)):
    company = _company_or_404(session, slug)
    return {"slug": company.slug, "name": company.canonical_name, "sector": company.sector,
            "website": company.website_domain, "description": company.description,
            "match_rule": company.match_rule,
            "aliases": sorted(a.alias for a in company.aliases),
            **_activity(session, company),
            "signals": _signals(session, Signal.company_id == company.id)}


@app.get("/api/signals")
def signals(session: Session = Depends(get_session)):
    return _signals(session, limit=100)


@app.get("/api/compare")
def compare(slugs: list[str] = Query(..., min_length=2, max_length=4),
            session: Session = Depends(get_session)):
    return [_summary(session, _company_or_404(session, slug)) for slug in slugs]


class WatchInput(BaseModel):
    note: str = Field("", max_length=2000)
    alert_min_severity: Literal["low", "medium", "high"] = "medium"


@app.get("/api/watchlist")
def watchlist(session: Session = Depends(get_session)):
    rows = session.execute(
        select(WatchlistEntry, Company).join(Company).order_by(Company.canonical_name)).all()
    result = []
    for entry, company in rows:
        levels = [k for k, v in SEVERITY.items() if v >= SEVERITY[entry.alert_min_severity]]
        result.append({"slug": company.slug, "name": company.canonical_name, "note": entry.note,
                       "alert_min_severity": entry.alert_min_severity,
                       "alerts": _signals(session, Signal.company_id == company.id,
                                          Signal.severity.in_(levels))})
    return result


@app.put("/api/watchlist/{slug}")
def watch(slug: str, body: WatchInput, session: Session = Depends(get_session)):
    company = _company_or_404(session, slug)
    session.merge(WatchlistEntry(company_id=company.id, **body.model_dump()))
    session.commit()
    return {"ok": True}


@app.delete("/api/watchlist/{slug}")
def unwatch(slug: str, session: Session = Depends(get_session)):
    entry = session.get(WatchlistEntry, _company_or_404(session, slug).id)
    if entry:
        session.delete(entry)
        session.commit()
    return {"ok": True}


class CompanyInput(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    domain: str = Field("", max_length=255)


class FetchInput(BaseModel):
    days: int = Field(30, ge=1, le=365)


def _has_demo(session: Session) -> bool:
    return session.scalar(select(Post.id).where(Post.source == DEMO_SOURCE).limit(1)) is not None


def _refresh(session: Session) -> None:
    analyze_posts(session)
    detect_signals(session)


@app.post("/api/demo")
def load_demo(session: Session = Depends(get_session)):
    if session.scalar(select(Post.id).where(Post.source != DEMO_SOURCE).limit(1)):
        raise HTTPException(409, "Real or imported posts exist; demo data would mix with them.")
    inserted = seed_demo(session)
    _refresh(session)
    session.commit()
    return {"message": f"Loaded {inserted} synthetic posts."}


@app.delete("/api/demo")
def remove_demo(session: Session = Depends(get_session)):
    clear_demo(session)
    _refresh(session)
    session.commit()
    return {"message": "Synthetic demo data removed."}


@app.post("/api/companies")
def create_company(body: CompanyInput, session: Session = Depends(get_session)):
    if _has_demo(session):
        raise HTTPException(409, "Demo data is loaded. Run CLEARDEMO first.")
    slug = re.sub(r"[^a-z0-9]+", "", body.name.lower())
    if not slug:
        raise HTTPException(422, "Name needs at least one letter or digit (a-z, 0-9).")
    if get_company(session, slug):
        raise HTTPException(409, f"{slug.upper()} already exists.")
    add_company(session, slug, body.name.strip(), [], clean_domain(body.domain))
    session.commit()
    return {"slug": slug, "message": f"Added {slug.upper()}."}


@app.post("/api/companies/{slug}/fetch")
def fetch_company(slug: str, body: FetchInput, session: Session = Depends(get_session)):
    if _has_demo(session):
        raise HTTPException(409, "Demo data is loaded. Run CLEARDEMO first.")
    company = _company_or_404(session, slug)
    queries = [q for q in (company.canonical_name, company.website_domain) if q]
    parts, failures, succeeded = [], [], False
    try:
        totals = {"inserted": 0, "matched": 0}
        for query in queries:
            result = ingest_hackernews(session, query, body.days)
            totals = {key: totals[key] + result[key] for key in totals}
        session.commit()
        succeeded = True
        parts.append(f"Hacker News: {totals['matched']} confirmed of {totals['inserted']} new")
    except (RuntimeError, httpx.HTTPError) as error:
        session.rollback()
        failures.append(f"Hacker News failed: {error}")
    if company.match_rule:
        try:
            result = ingest_news(session, _company_or_404(session, slug), body.days)
            session.commit()
            succeeded = True
            parts.append(f"Indian news: {result['inserted']} new headlines")
        except (RuntimeError, httpx.HTTPError) as error:
            session.rollback()
            failures.append(f"News failed: {error}")
    else:
        parts.append(f"News skipped: set MATCH {slug.upper()} NAME or context words first")
    if not succeeded:
        raise HTTPException(502, " | ".join(failures))
    _refresh(session)
    session.commit()
    return {"message": " | ".join(parts + failures)}


@app.get("/api/discover")
def discover(q: str = Query("", max_length=60)):
    """Live Indian startup headlines for finding companies to track. Nothing is stored."""
    words = re.sub(r"[^\w\s-]", " ", q).strip()
    try:
        return search(f'{STARTUP_QUERY} "{words}"' if len(words) > 2 else STARTUP_QUERY, days=14)[:75]
    except (RuntimeError, httpx.HTTPError) as error:
        raise HTTPException(502, str(error)) from None


class SettingsInput(BaseModel):
    domain: str | None = Field(None, max_length=255)
    match_rule: str | None = Field(None, max_length=500)


@app.patch("/api/companies/{slug}")
def update_company(slug: str, body: SettingsInput, session: Session = Depends(get_session)):
    company = _company_or_404(session, slug)
    if body.domain is not None:
        company.website_domain = clean_domain(body.domain) or None
    if body.match_rule is not None:
        rule = body.match_rule.strip().lower()
        company.match_rule = None if rule in ("", "domain") else rule
    # Forget the checkpoints so the next fetch looks back over the full period again.
    session.execute(delete(SourceCursor).where(
        SourceCursor.query.in_([company.canonical_name, company.website_domain or ""])))
    # Headlines are filtered when fetched, so drop them and let FETCH apply the new rule.
    session.execute(delete(Post).where(Post.company_id == company.id, Post.source == NEWS_SOURCE))
    rematch(session)
    _refresh(session)
    session.commit()
    count = session.scalar(select(func.count()).select_from(Post)
                           .where(Post.company_id == company.id))
    return {"message": f"Saved. {count} stored posts now match {slug.upper()}."}


@app.delete("/api/companies/{slug}")
def delete_company(slug: str, session: Session = Depends(get_session)):
    company = _company_or_404(session, slug)
    session.execute(delete(SourceCursor).where(
        SourceCursor.query.in_([company.canonical_name, company.website_domain or ""])))
    session.execute(delete(Post).where(Post.company_id == company.id))
    session.delete(company)
    session.commit()
    return {"message": f"Removed {slug.upper()} and its posts."}


if WEB_DIST.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
