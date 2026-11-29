import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from startup_signal.analysis import analyze_posts, classify_intent, classify_sentiment
from startup_signal.api import app, get_session
from startup_signal.companies import add_company
from startup_signal.demo import seed_demo
from startup_signal.hackernews import fetch_page, ingest_hackernews, match_text
from startup_signal.models import ModelPrediction, Post, Signal
from startup_signal.signals import detect_signals, robust_z


@pytest.fixture
def demo(session):
    seed_demo(session)
    analyze_posts(session)
    detect_signals(session)
    session.commit()
    return session


@pytest.fixture
def client(demo):
    app.dependency_overrides[get_session] = lambda: demo
    yield TestClient(app, headers={"X-Terminal": "1"})
    app.dependency_overrides.clear()


def kinds(session, slug):
    from startup_signal.companies import get_company
    company = get_company(session, slug)
    return set(session.scalars(
        select(Signal.signal_type).where(Signal.company_id == company.id)))


def test_classifier_basics():
    assert classify_sentiment("fast and reliable")[0] == "positive"
    assert classify_sentiment("not good")[0] == "negative"
    assert classify_sentiment("great but broken")[0] == "mixed"
    assert classify_intent("Looking at pricing")[0] == "purchase_intent"
    assert classify_sentiment("Looking at pricing")[0] == "neutral"  # intent != sentiment


def test_robust_z_ignores_one_old_outlier():
    score, centre = robust_z(20, [2] * 13 + [100])
    assert centre == 2 and score > 3.5


def test_demo_scenarios_are_detected(demo):
    assert "contributor_surge" in kinds(demo, "quillbyte")
    assert "dissatisfaction_surge" in kinds(demo, "lumenledger")
    assert "duplicate_content" in kinds(demo, "ferrodyne")
    # The copy-paste campaign must not count as genuine growth.
    assert "contributor_surge" not in kinds(demo, "ferrodyne")
    assert kinds(demo, "tidepoolhq") == set()


def test_pipeline_is_idempotent(demo):
    count = lambda model: demo.scalar(select(func.count()).select_from(model))
    before = [count(m) for m in (Post, ModelPrediction, Signal)]
    assert seed_demo(demo) == 0
    assert analyze_posts(demo) == 0
    detect_signals(demo)
    assert [count(m) for m in (Post, ModelPrediction, Signal)] == before


def test_api_search_profile_compare(client):
    overview = client.get("/api/overview").json()
    assert overview["synthetic"] is True
    assert overview["latest_post_at"].startswith("2026-11-28")
    assert overview["latest_post_at"].endswith("+00:00")
    assert [c["slug"] for c in client.get("/api/companies?q=quill").json()] == ["quillbyte"]
    assert client.get("/api/companies?q=%25").json() == []
    profile = client.get("/api/companies/quillbyte").json()
    assert len(profile["series"]) == 30 and profile["signals"]
    assert len(client.get("/api/compare?slugs=quillbyte&slugs=ferrodyne").json()) == 2
    assert client.get("/api/compare?slugs=quillbyte").status_code == 422
    assert client.get("/api/companies/nope").status_code == 404
    assert client.get("/api/signals").json()


def test_api_watchlist(client):
    body = {"note": "call founder", "alert_min_severity": "low"}
    assert client.put("/api/watchlist/quillbyte", json=body).status_code == 200
    [entry] = client.get("/api/watchlist").json()
    assert entry["note"] == "call founder" and entry["alerts"]
    assert client.put("/api/watchlist/quillbyte",
                      json={"alert_min_severity": "x"}).status_code == 422
    client.delete("/api/watchlist/quillbyte")
    assert client.get("/api/watchlist").json() == []


def test_api_rejects_foreign_host(client):
    assert client.get("/api/overview", headers={"host": "evil.example"}).status_code == 400


def test_hn_connector_with_a_fake_api(session):
    add_company(session, "q", "Quillbyte", [], "quillbyte.example").match_rule = "name"
    hits = [
        {"objectID": "1", "author": "a", "created_at_i": 1793000000,
         "comment_text": "<p>Trying Quillbyte today</p>"},
        {"objectID": "2", "author": "b", "created_at_i": 1793000100, "title": "Unrelated"},
    ]
    fake = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"hits": hits, "nbPages": 1})))
    assert ingest_hackernews(session, "Quillbyte", client=fake)["inserted"] == 2
    assert ingest_hackernews(session, "Quillbyte", client=fake)["duplicates"] == 2
    statuses = session.scalars(select(Post.match_status).order_by(Post.source_post_id)).all()
    assert statuses == ["matched", "unmatched"]


def test_hn_retries_then_gives_up():
    waits = []
    fake = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    with pytest.raises(RuntimeError):
        fetch_page(fake, {}, sleep=waits.append)
    assert waits == [1, 2, 4]


def test_text_matching_respects_word_boundaries(session):
    company = add_company(session, "o", "Orbit", [])
    company.match_rule = "name"
    assert match_text("Planets in orbital paths", "", [company])[0] == "unmatched"
    assert match_text("Orbit shipped", "", [company])[0] == "matched"


def test_changes_require_the_terminal_header(client):
    assert client.post("/api/demo", headers={"X-Terminal": ""}).status_code == 403


def test_demo_and_real_data_do_not_mix(client):
    assert client.post("/api/companies", json={"name": "Real Co"}).status_code == 409
    assert client.delete("/api/demo").status_code == 200
    assert client.get("/api/companies").json() == []
    assert client.post("/api/companies", json={"name": "Real Co"}).json()["slug"] == "realco"
    assert client.post("/api/companies", json={"name": "Real Co"}).status_code == 409
    assert client.post("/api/companies", json={"name": "!!"}).status_code == 422
    assert client.post("/api/demo").status_code == 200  # no real posts yet


def test_common_phrase_name_needs_website_or_context(session):
    company = add_company(session, "nrs", "Not Rocket Science", [], "nrs.example")
    phrase = "Brewing coffee is not rocket science."
    assert match_text(phrase, "", [company])[0] == "unmatched"
    assert match_text("See https://www.nrs.example/work", "", [company])[0] == "matched"
    company.match_rule = "india, agency"
    assert match_text(phrase, "", [company])[0] == "unmatched"
    assert match_text("Not Rocket Science, an agency we hired", "", [company])[0] == "matched"
    assert match_text("An agency in India", "", [company])[0] == "unmatched"  # name required


def test_changing_the_rule_rematches_stored_posts(session):
    add_company(session, "nrs", "Not Rocket Science", [])
    session.commit()
    hits = [{"objectID": "9", "author": "a", "created_at_i": 1793000000,
             "comment_text": "It is not rocket science"}]
    fake = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"hits": hits, "nbPages": 1})))
    assert ingest_hackernews(session, "Not Rocket Science", client=fake)["matched"] == 0
    session.commit()
    app.dependency_overrides[get_session] = lambda: session
    try:
        api = TestClient(app, headers={"X-Terminal": "1"})
        patch = lambda rule: api.patch("/api/companies/nrs", json={"match_rule": rule})
        assert "1 stored posts" in patch("name").json()["message"]
        assert "0 stored posts" in patch("domain").json()["message"]
        api.patch("/api/companies/nrs", json={"domain": "https://www.NRS.example/x"})
        assert api.get("/api/companies/nrs").json()["website"] == "nrs.example"
        assert api.delete("/api/companies/nrs").status_code == 200
        assert api.get("/api/companies").json() == []
    finally:
        app.dependency_overrides.clear()


def test_upgrade_clears_old_name_only_matches(tmp_path):
    from alembic import command
    from sqlalchemy import text
    from startup_signal.db import alembic_config, make_engine

    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    command.upgrade(alembic_config(url), "0003")
    engine = make_engine(url)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO companies (id, slug, canonical_name) VALUES ('c', 'n', 'N')"))
        conn.execute(text(
            "INSERT INTO posts (id, source, source_post_id, text, published_at, company_mention, "
            "company_id, match_status, match_method) VALUES ('p', 'hackernews', '1', 't', "
            "'2026-11-01 00:00:00', 'N', 'c', 'matched', 'alias_in_text')"))
    command.upgrade(alembic_config(url), "head")
    with engine.connect() as conn:
        assert conn.execute(text("SELECT company_id, match_status FROM posts")).one() == (
            None, "unmatched")
    engine.dispose()
