"""Interpretable anomaly detection on distinct contributors per day.

robust z = (observed - median) / max(1.4826 * MAD, sqrt(median), 1)
over the previous 14 days, with silent days counted as zero. Identical texts on
the same day count once. Thresholds are chosen by hand and NOT backtested.
"""
import re
from collections import defaultdict
from datetime import date, timedelta, timezone
from statistics import median

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .analysis import MODEL_VERSION
from .models import Company, ModelPrediction, Post, Signal

_UTC = timezone.utc
DETECTOR_VERSION = "robust-z-v1"
BASELINE_DAYS = 14
THRESHOLD = 3.5
MINIMUM_COUNT = 5

SERIES = {
    "contributor_surge": "distinct contributors",
    "purchase_intent_surge": "contributors showing purchase intent",
    "dissatisfaction_surge": "contributors showing dissatisfaction",
}


def robust_z(observed: float, history: list[int]) -> tuple[float, float]:
    centre = median(history)
    mad = median(abs(value - centre) for value in history)
    scale = max(1.4826 * mad, centre ** 0.5, 1.0)
    return (observed - centre) / scale, centre


def _fingerprint(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _distinct(posts: list) -> list:
    """One post per author and per identical text."""
    authors, texts, kept = set(), set(), []
    for post in posts:
        author = post.author_id and (post.source, post.author_id)
        text = _fingerprint(post.text)
        if (author and author in authors) or text in texts:
            continue
        authors.add(author)
        texts.add(text)
        kept.append(post)
    return kept


def _signal(company_id, kind, day, score, sample, confidence, explanation, evidence):
    return Signal(
        company_id=company_id, signal_type=kind, observed_on=day,
        baseline_start=day - timedelta(days=BASELINE_DAYS), baseline_end=day - timedelta(days=1),
        score=round(score, 2),
        severity="high" if score >= 7 else "medium" if score >= 5 else "low",
        confidence=confidence, sample_size=sample, detector_version=DETECTOR_VERSION,
        explanation=explanation, evidence=[str(p.id) for p in evidence[:10]],
    )


def detect_signals(session: Session) -> int:
    """Recompute all signals for this detector version. Caller commits."""
    session.execute(delete(Signal).where(Signal.detector_version == DETECTOR_VERSION))
    intents = dict(session.execute(
        select(ModelPrediction.post_id, ModelPrediction.label).where(
            ModelPrediction.task == "intent", ModelPrediction.model_version == MODEL_VERSION)
    ).all())
    found = []

    for company_id in session.scalars(select(Company.id).where(Company.is_active)).all():
        by_day: dict[date, list] = defaultdict(list)
        for post in session.scalars(
            select(Post).where(Post.company_id == company_id).order_by(Post.published_at, Post.id)
        ):
            by_day[post.published_at.astimezone(tz=_UTC).date()].append(post)
        if not by_day:
            continue

        series = {kind: {} for kind in SERIES}
        for day, posts in by_day.items():
            kept = _distinct(posts)
            series["contributor_surge"][day] = kept
            series["purchase_intent_surge"][day] = [
                p for p in kept if intents.get(p.id) == "purchase_intent"]
            series["dissatisfaction_surge"][day] = [
                p for p in kept if intents.get(p.id) == "dissatisfaction"]

            repeated = len(posts) - len({_fingerprint(p.text) for p in posts})
            if len(posts) >= MINIMUM_COUNT and repeated / len(posts) >= 0.5:
                found.append(_signal(
                    company_id, "duplicate_content", day, 10 * repeated / len(posts),
                    len(posts), "medium",
                    f"{repeated} of {len(posts)} posts repeat another post's text. "
                    "Possible copy-paste or coordinated activity; review before trusting volume.",
                    posts))

        first = min(by_day)
        for kind, label in SERIES.items():
            for day, posts in series[kind].items():
                if day - first < timedelta(days=BASELINE_DAYS):
                    continue  # not enough history to define "normal"
                history = [len(series[kind].get(day - timedelta(days=n), []))
                           for n in range(1, BASELINE_DAYS + 1)]
                score, centre = robust_z(len(posts), history)
                if len(posts) < MINIMUM_COUNT or score < THRESHOLD:
                    continue
                sources = len({p.source for p in posts})
                confidence = "high" if len(posts) >= 20 and sources >= 2 else (
                    "medium" if len(posts) >= 10 else "low")
                found.append(_signal(
                    company_id, kind, day, score, len(posts), confidence,
                    f"{len(posts)} {label} on {day} against a {BASELINE_DAYS}-day median of "
                    f"{centre:g}, from {sources} source(s). Robust z = {score:.1f}.",
                    posts))

    session.add_all(found)
    session.flush()
    return len(found)
