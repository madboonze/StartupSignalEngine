"""ORM models. Schema changes go through Alembic migrations."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Index, JSON, MetaData, String, Text,
    UniqueConstraint, func, true,
)
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC on every database (SQLite drops timezone information)."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return value.astimezone(timezone.utc) if value else value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Company(Base):
    """Canonical company identity."""
    __tablename__ = "companies"
    __table_args__ = (CheckConstraint("slug <> ''", name="slug_not_empty"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    canonical_name: Mapped[str] = mapped_column(String(255))
    website_domain: Mapped[str | None] = mapped_column(String(255), index=True)
    # How free text is matched: NULL = domain only; "name" = name is enough;
    # otherwise comma-separated words, one of which must appear beside the name.
    match_rule: Mapped[str | None] = mapped_column(Text)
    sector: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(default=True, server_default=true())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, server_default=func.now(), onupdate=func.now()
    )

    aliases: Mapped[list["CompanyAlias"]] = relationship(
        back_populates="company", cascade="all, delete-orphan", passive_deletes=True
    )


class CompanyAlias(Base):
    """A name a company is known by. Deliberately NOT unique across companies."""
    __tablename__ = "company_aliases"
    __table_args__ = (
        UniqueConstraint("company_id", "normalized_alias"),
        CheckConstraint("normalized_alias <> ''", name="normalized_alias_not_empty"),
        Index(None, "normalized_alias"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    alias: Mapped[str] = mapped_column(String(255))
    normalized_alias: Mapped[str] = mapped_column(String(255))

    company: Mapped[Company] = relationship(back_populates="aliases")


class Post(Base):
    """A source record plus the result of exact alias matching."""
    __tablename__ = "posts"
    __table_args__ = (
        UniqueConstraint("source", "source_post_id"),
        CheckConstraint(
            "match_status IN ('matched', 'unmatched', 'ambiguous')", name="match_status_valid"
        ),
        CheckConstraint(
            "(match_status = 'matched') = (company_id IS NOT NULL)", name="match_consistent"
        ),
        Index(None, "company_id", "published_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(50))
    source_post_id: Mapped[str] = mapped_column(String(255))
    author_id: Mapped[str | None] = mapped_column(String(255))
    text: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime)
    company_mention: Mapped[str] = mapped_column(Text)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"))
    matched_alias: Mapped[str | None] = mapped_column(String(255))
    match_status: Mapped[str] = mapped_column(String(20))
    match_method: Mapped[str | None] = mapped_column(String(30))
    match_confidence: Mapped[float | None]
    url: Mapped[str | None] = mapped_column(Text)
    # Hand-written labels carried by the sample CSV. These are NOT model output.
    sample_sentiment_label: Mapped[str | None] = mapped_column(String(50))
    sample_intent_label: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, server_default=func.now())


class CompanyDailyMetric(Base):
    __tablename__ = "company_daily_metrics"

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True
    )
    metric_date: Mapped[date] = mapped_column(primary_key=True)  # UTC calendar day
    mention_count: Mapped[int]
    unique_authors: Mapped[int]
    positive_count: Mapped[int]
    negative_count: Mapped[int]
    neutral_count: Mapped[int]


class ModelPrediction(Base):
    """Derived labels, kept apart from source records so they can be recomputed."""
    __tablename__ = "model_predictions"
    __table_args__ = (UniqueConstraint("post_id", "model_version", "task"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("posts.id", ondelete="CASCADE"))
    model_version: Mapped[str] = mapped_column(String(50))
    task: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(50))
    confidence: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, server_default=func.now())


class Signal(Base):
    __tablename__ = "signals"
    __table_args__ = (
        UniqueConstraint("company_id", "signal_type", "observed_on", "detector_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    signal_type: Mapped[str] = mapped_column(String(50))
    observed_on: Mapped[date]
    baseline_start: Mapped[date]
    baseline_end: Mapped[date]
    score: Mapped[float]
    severity: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[str] = mapped_column(String(10))
    sample_size: Mapped[int]
    detector_version: Mapped[str] = mapped_column(String(50))
    explanation: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSON)
    detected_at: Mapped[datetime] = mapped_column(UTCDateTime, server_default=func.now())


class WatchlistEntry(Base):
    """Single local workspace. Organizations and users are not implemented yet."""
    __tablename__ = "watchlist_entries"

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True
    )
    note: Mapped[str] = mapped_column(Text, default="")
    alert_min_severity: Mapped[str] = mapped_column(String(10), default="medium")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, server_default=func.now())


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(50))
    query: Mapped[str] = mapped_column(String(255))
    inserted: Mapped[int]
    duplicates: Mapped[int]
    finished_at: Mapped[datetime] = mapped_column(UTCDateTime, server_default=func.now())


class SourceCursor(Base):
    __tablename__ = "source_cursors"

    source: Mapped[str] = mapped_column(String(50), primary_key=True)
    query: Mapped[str] = mapped_column(String(255), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)
