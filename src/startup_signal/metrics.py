"""Daily aggregates and the demonstration spike rule."""
from sqlalchemy import Date, cast, delete, func, insert, select
from sqlalchemy.orm import Session

from .models import Company, CompanyDailyMetric, Post


def rebuild_daily_metrics(session: Session) -> int:
    """Rebuild daily aggregates (UTC days) from company-matched posts.

    Does not commit: the delete and insert succeed or fail together.
    """
    if session.get_bind().dialect.name == "sqlite":
        day = func.date(Post.published_at)  # stored as UTC
    else:
        day = cast(func.timezone("UTC", Post.published_at), Date)

    def count_label(label: str):
        return func.count().filter(Post.sample_sentiment_label == label)

    source = (
        select(
            Post.company_id, day, func.count(), func.count(Post.author_id.distinct()),
            count_label("positive"), count_label("negative"), count_label("neutral"),
        )
        .where(Post.company_id.is_not(None))
        .group_by(Post.company_id, day)
    )
    session.execute(delete(CompanyDailyMetric))
    result = session.execute(
        insert(CompanyDailyMetric).from_select(
            ["company_id", "metric_date", "mention_count", "unique_authors",
             "positive_count", "negative_count", "neutral_count"],
            source,
        ).returning(CompanyDailyMetric.company_id)
    )
    return len(result.all())


def get_daily_metrics(session: Session) -> list[tuple[CompanyDailyMetric, str]]:
    rows = session.execute(
        select(CompanyDailyMetric, Company.canonical_name)
        .join(Company, Company.id == CompanyDailyMetric.company_id)
        .order_by(CompanyDailyMetric.metric_date, Company.canonical_name)
    )
    return [(metric, name) for metric, name in rows]


def simple_spike_alerts(session: Session, minimum_history: int = 3,
                        multiplier: float = 2.0) -> list[dict]:
    """Compare the latest day to the mean of earlier observed days.

    This is an MVP heuristic, not a statistically calibrated anomaly detector.
    Production detection must account for seasonality, variance, missing days,
    source changes and multiple testing.
    """
    companies = session.scalars(
        select(Company).where(Company.is_active).order_by(Company.canonical_name)
    ).all()
    alerts = []

    for company in companies:
        rows = session.execute(
            select(CompanyDailyMetric.metric_date, CompanyDailyMetric.mention_count)
            .where(CompanyDailyMetric.company_id == company.id)
            .order_by(CompanyDailyMetric.metric_date)
        ).all()
        if len(rows) < minimum_history + 1:
            continue

        history = [r.mention_count for r in rows[:-1]]
        latest = rows[-1]
        baseline = sum(history) / len(history)
        if baseline > 0 and latest.mention_count >= baseline * multiplier:
            alerts.append({
                "company": company.canonical_name,
                "date": latest.metric_date.isoformat(),
                "today_mentions": latest.mention_count,
                "historical_mean": round(baseline, 2),
                "multiple": round(latest.mention_count / baseline, 2),
            })
    return alerts
