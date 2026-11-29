"""company match rules; unassign name-only Hacker News matches

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("match_rule", sa.Text(), nullable=True))
    # Name-only matches put unrelated posts under companies named like common phrases.
    # The posts are kept; they just stop counting for any company.
    op.execute(
        "UPDATE posts SET company_id = NULL, matched_alias = NULL, match_method = NULL, "
        "match_confidence = NULL, match_status = 'unmatched' "
        "WHERE source = 'hackernews' AND match_method = 'alias_in_text'"
    )
    # Derived from those matches; rebuilt by the next fetch or analysis.
    op.execute("DELETE FROM signals")
    op.execute("DELETE FROM source_cursors")


def downgrade() -> None:
    op.drop_column("companies", "match_rule")
