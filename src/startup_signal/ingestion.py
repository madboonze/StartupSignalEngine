"""Idempotent CSV ingestion."""
import csv
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from .companies import find_candidates
from .db import insert_for
from .models import Post

REQUIRED_COLUMNS = {
    "source", "source_post_id", "author_id", "text",
    "published_at", "company_mention"
}


def _clean(record: dict, key: str) -> str:
    return (record.get(key) or "").strip()


def _parse_timestamp(value: str, line: int) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))  # "Z" needs this on 3.10
    except ValueError:
        raise ValueError(f"CSV line {line}: invalid published_at {value!r}") from None
    if parsed.tzinfo is None:
        raise ValueError(f"CSV line {line}: published_at {value!r} has no timezone")
    return parsed.astimezone(timezone.utc)


def ingest_csv(session: Session, file_path: str) -> dict:
    """Load a CSV of posts. Does not commit: the caller owns the transaction."""
    result = {"inserted": 0, "duplicates": 0, "unmatched": 0, "ambiguous": 0}

    with Path(file_path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"CSV is missing required columns: {sorted(missing)}")

        for record in reader:
            line = reader.line_num
            for key in ("source", "source_post_id", "text"):
                if not _clean(record, key):
                    raise ValueError(f"CSV line {line}: {key} is empty")

            mention = _clean(record, "company_mention")
            candidates = find_candidates(session, mention)
            status = {0: "unmatched", 1: "matched"}.get(len(candidates), "ambiguous")
            company, alias = candidates[0] if status == "matched" else (None, None)
            if status != "matched":
                result[status] += 1

            statement = insert_for(session)(Post).values(
                source=_clean(record, "source"),
                source_post_id=_clean(record, "source_post_id"),
                author_id=_clean(record, "author_id") or None,
                text=_clean(record, "text"),
                published_at=_parse_timestamp(_clean(record, "published_at"), line),
                company_mention=mention,
                company_id=company.id if company else None,
                matched_alias=alias,
                match_status=status,
                match_method="exact_alias" if status == "matched" else None,
                match_confidence=1.0 if status == "matched" else None,
                sample_sentiment_label=_clean(record, "sentiment_label") or None,
                sample_intent_label=_clean(record, "intent_label") or None,
            ).on_conflict_do_nothing(
                index_elements=["source", "source_post_id"]
            ).returning(Post.id)

            inserted = session.execute(statement).scalar_one_or_none() is not None
            result["inserted" if inserted else "duplicates"] += 1

    return result
