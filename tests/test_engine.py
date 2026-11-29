from pathlib import Path

import pytest
from sqlalchemy import func, select

from startup_signal.companies import add_company, resolve_company
from startup_signal.ingestion import ingest_csv
from startup_signal.metrics import (
    get_daily_metrics, rebuild_daily_metrics, simple_spike_alerts,
)
from startup_signal.models import Post

HEADER = "source,source_post_id,author_id,text,published_at,company_mention,sentiment_label\n"
SAMPLE = Path(__file__).parent.parent / "data" / "sample_posts.csv"


def write_csv(tmp_path, *rows):
    path = tmp_path / "posts.csv"
    path.write_text(HEADER + "".join(f"{row}\n" for row in rows), encoding="utf-8")
    return str(path)


def test_alias_resolution(session):
    add_company(session, "novaai", "NovaAI", ["Nova AI"])
    company, alias = resolve_company(session, "nova-ai")
    assert company.slug == "novaai"
    assert alias == "NovaAI"


def test_import_is_idempotent(session, tmp_path):
    add_company(session, "novaai", "NovaAI", ["Nova AI"])
    csv_file = write_csv(tmp_path, "demo,1,u1,Great product,2026-10-20T10:00:00Z,NovaAI,")
    first = ingest_csv(session, csv_file)
    session.commit()
    second = ingest_csv(session, csv_file)
    assert first["inserted"] == 1
    assert second["inserted"] == 0
    assert second["duplicates"] == 1


def test_daily_metrics(session, tmp_path):
    add_company(session, "novaai", "NovaAI", [])
    ingest_csv(session, write_csv(
        tmp_path,
        "demo,1,u1,Great,2026-10-20T10:00:00Z,NovaAI,positive",
        "demo,2,u2,Bad,2026-10-20T11:00:00Z,NovaAI,negative",
    ))
    assert rebuild_daily_metrics(session) == 1
    assert rebuild_daily_metrics(session) == 1  # rebuilding does not duplicate
    row, _ = get_daily_metrics(session)[0]
    assert (row.mention_count, row.unique_authors) == (2, 2)
    assert (row.positive_count, row.negative_count) == (1, 1)


def test_metric_days_are_utc(session, tmp_path):
    add_company(session, "novaai", "NovaAI", [])
    ingest_csv(session, write_csv(
        tmp_path, "demo,1,u1,Late,2026-10-21T02:00:00+04:00,NovaAI,"))
    rebuild_daily_metrics(session)
    assert get_daily_metrics(session)[0][0].metric_date.isoformat() == "2026-10-20"


def test_unmatched_and_ambiguous_posts_are_kept_unassigned(session, tmp_path):
    add_company(session, "a", "Orbit Robotics", ["Orbit"])
    add_company(session, "b", "Orbit HQ", ["Orbit"])
    result = ingest_csv(session, write_csv(
        tmp_path,
        "demo,1,u1,x,2026-10-20T10:00:00Z,Orbit,",
        "demo,2,u2,y,2026-10-20T10:00:00Z,Nobody,",
    ))
    assert (result["ambiguous"], result["unmatched"]) == (1, 1)
    posts = session.scalars(select(Post).order_by(Post.source_post_id)).all()
    assert [p.match_status for p in posts] == ["ambiguous", "unmatched"]
    assert all(p.company_id is None for p in posts)
    assert posts[0].company_mention == "Orbit"
    assert rebuild_daily_metrics(session) == 0


@pytest.mark.parametrize("bad", ["yesterday", "2026-10-20T10:00:00"])
def test_bad_row_rolls_back_the_whole_file(session, tmp_path, bad):
    csv_file = write_csv(
        tmp_path,
        "demo,1,u1,ok,2026-10-20T10:00:00Z,X,",
        f"demo,2,u2,bad,{bad},X,",
    )
    with pytest.raises(ValueError, match="line 3"):
        ingest_csv(session, csv_file)
    session.rollback()
    assert session.scalar(select(func.count()).select_from(Post)) == 0


def test_sample_data_matches_previous_sqlite_results(session):
    add_company(session, "novaai", "NovaAI", ["Nova AI", "novaai.com"])
    assert ingest_csv(session, str(SAMPLE))["inserted"] == 15
    assert rebuild_daily_metrics(session) == 7
    assert [m.mention_count for m, _ in get_daily_metrics(session)] == [2, 1, 1, 1, 1, 1, 8]
    [alert] = simple_spike_alerts(session)
    assert (alert["date"], alert["multiple"], alert["historical_mean"]) == ("2026-10-26", 6.86, 1.17)
