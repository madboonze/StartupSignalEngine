import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from startup_signal.analysis import analyze_posts
from startup_signal.api import app, get_session
from startup_signal.companies import add_company
from startup_signal.gdelt import company_query, ingest_news, search
from startup_signal.models import Post

ARTICLES = {"articles": [
    {"title": "Acme Pay raises seed round", "url": "https://news.example/a",
     "domain": "news.example", "seendate": "20261120T101500Z"},
    {"title": "Weather today", "url": "https://news.example/b",
     "domain": "news.example", "seendate": "20261120T111500Z"},
    {"title": "broken record"},
]}


def fake(response):
    return httpx.Client(transport=httpx.MockTransport(lambda request: response))


def test_query_includes_context_words(session):
    company = add_company(session, "acmepay", "Acme Pay", [])
    assert company_query(company) == '"Acme Pay"'
    company.match_rule = "fintech"
    assert company_query(company) == '"Acme Pay" fintech'
    company.match_rule = "fintech, digital payments"
    assert company_query(company) == '"Acme Pay" (fintech OR "digital payments")'


def test_only_headlines_naming_the_company_are_stored(session):
    company = add_company(session, "acmepay", "Acme Pay", [])
    client = fake(httpx.Response(200, json=ARTICLES))
    assert ingest_news(session, company, client=client)["inserted"] == 0  # name not allowed
    company.match_rule = "name"
    assert ingest_news(session, company, client=client)["inserted"] == 1
    assert ingest_news(session, company, client=client)["duplicates"] == 1
    post = session.scalar(select(Post))
    assert (post.source, post.author_id, post.published_at.day) == ("gdelt-news", "news.example", 20)
    assert analyze_posts(session) == 0  # headlines get no sentiment or intent


def test_search_asks_for_indian_publishers_and_handles_errors():
    seen = []
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: seen.append(r.url.params["query"]) or httpx.Response(200, json={})))
    assert search("startup", client=client) == []
    assert "sourcecountry:india" in seen[0]
    with pytest.raises(RuntimeError, match="rejected"):
        search("x", client=fake(httpx.Response(200, text="Your query was too short")))
    waits = []
    with pytest.raises(RuntimeError, match="rate limiting"):
        search("x", client=fake(httpx.Response(429)), sleep=waits.append)
    assert waits == [6, 12]


def test_fetch_keeps_one_source_when_the_other_fails(session, monkeypatch):
    add_company(session, "acmepay", "Acme Pay", []).match_rule = "name"
    session.commit()

    def broken(*args, **kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr("startup_signal.api.ingest_hackernews", broken)
    monkeypatch.setattr("startup_signal.api.ingest_news",
                        lambda s, c, days: ingest_news(s, c, client=fake(
                            httpx.Response(200, json=ARTICLES))))
    app.dependency_overrides[get_session] = lambda: session
    try:
        api = TestClient(app, headers={"X-Terminal": "1"})
        message = api.post("/api/companies/acmepay/fetch", json={}).json()["message"]
        assert "1 new headlines" in message and "Hacker News failed" in message
        monkeypatch.setattr("startup_signal.api.ingest_news", broken)
        assert api.post("/api/companies/acmepay/fetch", json={}).status_code == 502
    finally:
        app.dependency_overrides.clear()
