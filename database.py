from pathlib import Path
import sqlite3

SCHEMA = '''
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS companies (
    company_id TEXT PRIMARY KEY,
    canonical_name TEXT NOT NULL,
    website_domain TEXT,
    sector TEXT,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS company_aliases (
    alias_id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id TEXT NOT NULL REFERENCES companies(company_id),
    alias TEXT NOT NULL,
    normalized_alias TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS raw_posts (
    post_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_post_id TEXT NOT NULL,
    author_id TEXT,
    text TEXT NOT NULL,
    published_at TEXT NOT NULL,
    company_id TEXT REFERENCES companies(company_id),
    matched_alias TEXT,
    sentiment_label TEXT,
    intent_label TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source, source_post_id)
);

CREATE INDEX IF NOT EXISTS idx_posts_company_date
ON raw_posts(company_id, published_at);

CREATE TABLE IF NOT EXISTS daily_company_metrics (
    company_id TEXT NOT NULL REFERENCES companies(company_id),
    metric_date TEXT NOT NULL,
    mention_count INTEGER NOT NULL,
    unique_authors INTEGER NOT NULL,
    positive_count INTEGER NOT NULL,
    negative_count INTEGER NOT NULL,
    neutral_count INTEGER NOT NULL,
    PRIMARY KEY(company_id, metric_date)
);
'''

def connect(db_path: str = "data/startup_signal.db") -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def initialize_database(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()
