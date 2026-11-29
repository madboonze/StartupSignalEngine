"""Deterministic SYNTHETIC data. Every company and post here is fictional."""
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .companies import add_company
from .db import insert_for
from .models import Company, Post

SOURCE = "synthetic-demo"
END = datetime(2026, 11, 28, tzinfo=timezone.utc)
DAYS = 45

COMPANIES = [
    ("quillbyte", "Quillbyte", "AI writing tools"),
    ("ferrodyne", "Ferrodyne Labs", "Industrial robotics"),
    ("lumenledger", "LumenLedger", "Fintech infrastructure"),
    ("tidepoolhq", "Tidepool HQ", "Developer tools"),
]

PHRASES = {
    "positive": ["{c} saved our team hours this week", "{c} is fast and reliable",
                 "Really impressive release from {c}", "I recommend {c}, easy to set up"],
    "neutral": ["Anyone tried {c}?", "{c} posted a changelog", "Reading the docs for {c}",
                "How does {c} compare with other options"],
    "purchase": ["Looking at {c} pricing for our team", "We started a {c} trial today",
                 "Thinking about the paid plan for {c}", "We bought a {c} subscription"],
    "developer": ["The {c} API integration took an afternoon", "Is there a {c} SDK on GitHub?"],
    "negative": ["{c} is broken after the update", "Frustrating bug in {c} export",
                 "We cancelled {c}, too slow", "{c} crashes on large files"],
}


def _text(rng: random.Random, name: str, mood: str, number: int) -> str:
    return f"{rng.choice(PHRASES[mood]).format(c=name)} (synthetic post {number})"


def clear_demo(session: Session) -> None:
    """Remove only the synthetic posts and the fictional companies."""
    session.execute(delete(Post).where(Post.source == SOURCE))
    slugs = [slug for slug, _, _ in COMPANIES]
    for company in session.scalars(select(Company).where(Company.slug.in_(slugs))):
        session.delete(company)
    session.flush()


def seed_demo(session: Session) -> int:
    rng = random.Random(7)
    inserted = number = 0
    for slug, name, sector in COMPANIES:
        company = add_company(session, slug, name, [], f"{slug}.example", sector)
        company.description = f"Fictional company used for demonstration. Sector: {sector}."
        rows = []
        for age in range(DAYS - 1, -1, -1):
            day = END - timedelta(days=age)
            moods = rng.choices(["positive", "neutral", "purchase", "developer", "negative"],
                                [30, 35, 10, 15, 10], k=rng.randint(1, 5))
            if slug == "quillbyte" and age < 4:  # broad-based growth
                moods += rng.choices(["positive", "purchase", "developer"], [4, 4, 2],
                                     k=(5 - age) * 6)
            if slug == "lumenledger" and age < 3:  # product problem
                moods += ["negative"] * (14 - age * 3)
            for mood in moods:
                number += 1
                rows.append((day, _text(rng, name, mood, number), number))
            if slug == "ferrodyne" and age == 2:  # copy-paste campaign
                for _ in range(25):
                    number += 1
                    rows.append((day, f"{name} is the best, try it now", number))
        for day, text, key in rows:
            statement = insert_for(session)(Post).values(
                source=SOURCE, source_post_id=str(key), author_id=f"synthetic-{key}", text=text,
                published_at=day + timedelta(hours=rng.randint(0, 23), minutes=rng.randint(0, 59)),
                company_mention=name, company_id=company.id, matched_alias=name,
                match_status="matched", match_method="synthetic", match_confidence=1.0,
            ).on_conflict_do_nothing(
                index_elements=["source", "source_post_id"]).returning(Post.id)
            inserted += session.execute(statement).scalar_one_or_none() is not None
    return inserted
