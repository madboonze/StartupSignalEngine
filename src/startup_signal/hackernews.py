"""Hacker News connector using the public HN Search API (https://hn.algolia.com/api).

Review the provider's terms before commercial use or redistribution.
Posts are only assigned to a company when their text actually mentions it.
"""
import html
import re
import time
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import insert_for
from .models import Company, IngestionRun, Post, SourceCursor

URL = "https://hn.algolia.com/api/v1/search_by_date"
SOURCE = "hackernews"


def fetch_page(client: httpx.Client, params: dict, retries: int = 4,
               sleep=time.sleep) -> dict:
    """GET one page, backing off on rate limits, server errors and network errors."""
    for attempt in range(retries):
        try:
            response = client.get(URL, params=params)
            if response.status_code != 429 and response.status_code < 500:
                response.raise_for_status()
                return response.json()
        except httpx.TransportError:
            pass
        if attempt < retries - 1:
            sleep(2 ** attempt)
    raise RuntimeError(f"Hacker News API unavailable after {retries} attempts")


def _contains(haystack: str, term: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", haystack) is not None


def match_text(text: str, url: str, companies: list[Company]):
    """Return (status, company, alias, method, confidence) from the post's own content.

    A company's website always counts. A name alone counts only when the company's
    match_rule says so, because many names are also everyday phrases.
    """
    body = text.lower()
    haystack = f"{body} {url.lower()}"
    hits = []
    for company in companies:
        domain = (company.website_domain or "").lower()
        if domain and re.search(rf"(?<![a-z0-9-]){re.escape(domain)}(?![a-z0-9-])", haystack):
            hits.append((company, domain, "domain", 0.95))
            continue
        rule = (company.match_rule or "").strip().lower()
        if not rule:
            continue
        alias = next((a.alias for a in company.aliases if _contains(body, a.alias)), None)
        if alias is None:
            continue
        if rule == "name":
            hits.append((company, alias, "alias_in_text", 0.7))
        elif any(_contains(haystack, term.strip()) for term in rule.split(",") if term.strip()):
            hits.append((company, alias, "alias_and_context", 0.8))
    if len(hits) == 1:
        return ("matched", *hits[0])
    return ("ambiguous" if hits else "unmatched"), None, None, None, None


def _assignment(text: str, companies: list[Company]) -> dict:
    status, company, alias, method, confidence = match_text(text, "", companies)
    return dict(match_status=status, company_id=company.id if company else None,
                matched_alias=alias, match_method=method, match_confidence=confidence)


def rematch(session: Session) -> int:
    """Re-apply the current matching rules to every stored Hacker News post."""
    session.flush()
    companies = list(session.scalars(select(Company).where(Company.is_active)))
    matched = 0
    for post in session.scalars(select(Post).where(Post.source == SOURCE)):
        for field, value in _assignment(post.text, companies).items():
            setattr(post, field, value)
        matched += post.match_status == "matched"
    session.flush()
    return matched


def ingest_hackernews(session: Session, query: str, days: int = 30, max_pages: int = 10,
                      client: httpx.Client | None = None) -> dict:
    """Fetch stories and comments since the stored checkpoint. Caller commits."""
    cursor = session.get(SourceCursor, (SOURCE, query))
    since = cursor.last_seen_at - timedelta(hours=1) if cursor else (
        datetime.now(timezone.utc) - timedelta(days=days))
    companies = list(session.scalars(select(Company).where(Company.is_active)))
    client = client or httpx.Client(timeout=20)
    result = {"inserted": 0, "duplicates": 0, "matched": 0}
    newest = None

    for page in range(max_pages):
        data = fetch_page(client, {
            "query": f'"{query}"', "tags": "(story,comment)", "hitsPerPage": 100, "page": page,
            "numericFilters": f"created_at_i>{int(since.timestamp())}",
            "advancedSyntax": "true",
        })
        for hit in data["hits"]:
            raw = " ".join(filter(None, (hit.get("title"), hit.get("story_text"),
                                         hit.get("comment_text"))))
            text = html.unescape(re.sub(r"<[^>]+>", " ", raw)).strip()
            if not text:
                continue
            if hit.get("url"):
                text = f"{text} {hit['url']}"  # keep the linked address for re-matching
            published = datetime.fromtimestamp(hit["created_at_i"], timezone.utc)
            newest = max(newest or published, published)
            assignment = _assignment(text, companies)
            statement = insert_for(session)(Post).values(
                source=SOURCE, source_post_id=str(hit["objectID"]), author_id=hit.get("author"),
                text=text, published_at=published, company_mention=query,
                url=f"https://news.ycombinator.com/item?id={hit['objectID']}", **assignment,
            ).on_conflict_do_nothing(
                index_elements=["source", "source_post_id"]).returning(Post.id)
            added = session.execute(statement).scalar_one_or_none() is not None
            result["inserted" if added else "duplicates"] += 1
            result["matched"] += added and assignment["match_status"] == "matched"
        if page + 1 >= data["nbPages"]:
            break
    else:
        raise RuntimeError("Too many results to fetch completely; use a smaller number of days.")

    if newest:
        session.merge(SourceCursor(source=SOURCE, query=query, last_seen_at=newest))
    session.add(IngestionRun(source=SOURCE, query=query, inserted=result["inserted"],
                             duplicates=result["duplicates"]))
    return result
