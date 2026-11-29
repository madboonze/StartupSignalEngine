"""Indian news headlines from the GDELT DOC 2.0 API (no key required).

GDELT data may be used commercially with a citation and link to
https://www.gdeltproject.org/. Linked articles remain their publishers' property;
only headlines, links, publisher domains and dates are stored.
The API searches roughly the last three months and returns at most 250 articles.
"""
import hashlib
import time
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from .db import insert_for
from .hackernews import _contains
from .models import Company, IngestionRun, Post

URL = "https://api.gdeltproject.org/api/v2/doc/doc"
SOURCE = "gdelt-news"
MAX_RECORDS = 250
STARTUP_QUERY = "startup (funding OR raises OR launches OR acquires)"


def _phrase(term: str) -> str:
    term = term.replace('"', " ").strip()
    return f'"{term}"' if " " in term or "-" in term or "." in term else term


def company_query(company: Company) -> str:
    """Name phrase, plus the company's context words so the article must contain one."""
    query = f'"{company.canonical_name.replace(chr(34), " ")}"'
    rule = (company.match_rule or "").lower()
    if rule and rule != "name":
        terms = [_phrase(t) for t in rule.split(",") if t.strip()]
        query += f" ({' OR '.join(terms)})" if len(terms) > 1 else f" {terms[0]}"
    return query


def search(query: str, days: int = 90, client: httpx.Client | None = None,
           retries: int = 3, sleep=time.sleep) -> list[dict]:
    """Articles from Indian publishers, newest first."""
    client = client or httpx.Client(timeout=30)
    params = {"query": f"{query} sourcecountry:india sourcelang:english", "mode": "artlist",
              "format": "json", "sort": "datedesc", "maxrecords": MAX_RECORDS,
              "timespan": f"{max(1, min(days, 90))}d"}
    for attempt in range(retries):
        try:
            response = client.get(URL, params=params)
        except httpx.TransportError:
            response = None
        if response is not None and response.status_code != 429 and response.status_code < 500:
            response.raise_for_status()
            try:
                articles = response.json().get("articles", [])
            except ValueError:  # GDELT reports bad queries as plain text
                raise RuntimeError(f"GDELT rejected the search: {response.text[:200]}") from None
            return [a for a in (_article(raw) for raw in articles) if a]
        if attempt < retries - 1:
            sleep(6 * (attempt + 1))  # GDELT asks for several seconds between requests
    raise RuntimeError("GDELT is unavailable or rate limiting. Wait a minute and try again.")


def _article(raw: dict) -> dict | None:
    try:
        published = datetime.strptime(raw["seendate"], "%Y%m%dT%H%M%SZ")
        return {"title": raw["title"].strip(), "url": raw["url"], "publisher": raw["domain"],
                "published_at": published.replace(tzinfo=timezone.utc)}
    except (KeyError, ValueError, AttributeError):
        return None


def ingest_news(session: Session, company: Company, days: int = 90,
                client: httpx.Client | None = None, sleep=time.sleep) -> dict:
    """Store headlines for one company. A headline counts only if it names the company
    and the user has allowed name matching (see Company.match_rule). Caller commits."""
    query = company_query(company)
    result = {"inserted": 0, "duplicates": 0, "matched": 0}
    for article in search(query, days, client=client, sleep=sleep):
        alias = next((a.alias for a in company.aliases
                      if _contains(article["title"].lower(), a.alias)), None)
        matched = bool(company.match_rule and alias)
        if not matched:
            continue  # never store unrelated headlines
        statement = insert_for(session)(Post).values(
            source=SOURCE,
            source_post_id=hashlib.sha256(article["url"].encode()).hexdigest(),
            author_id=article["publisher"], text=article["title"],
            published_at=article["published_at"], company_mention=company.canonical_name,
            company_id=company.id, matched_alias=alias, match_status="matched",
            match_method="news_headline", match_confidence=0.7, url=article["url"],
        ).on_conflict_do_nothing(
            index_elements=["source", "source_post_id"]).returning(Post.id)
        added = session.execute(statement).scalar_one_or_none() is not None
        result["inserted" if added else "duplicates"] += 1
        result["matched"] += added
    session.add(IngestionRun(source=SOURCE, query=query[:255], inserted=result["inserted"],
                             duplicates=result["duplicates"]))
    return result
