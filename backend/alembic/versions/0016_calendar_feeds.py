"""calendar subscription feeds (M7.3)

calendar_feeds stores only the SHA-256 hash of each feed secret.
RLS: a member reads/updates their own rows (tenant + app_current_user()).
The public feed endpoint has no session, so a row is also visible when the
transaction-local setting app.feed_token_hash equals its hash: the caller
must already hold the secret to compute it. No DELETE grant (revocation is
a timestamp, history is kept).

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-29
"""

import os
import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _app_role() -> str:
    role = os.getenv("OPENCAMPUS_DB_APP_ROLE", "opencampus_app")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError(f"Invalid OPENCAMPUS_DB_APP_ROLE: {role!r}")
    return role


def upgrade() -> None:
    op.create_table(
        "calendar_feeds",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("institution_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("membership_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("token_hint", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_calendar_feeds_institution", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "membership_id"], ["memberships.institution_id", "memberships.id"],
                                name="fk_calendar_feeds_membership", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_calendar_feeds_user", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calendar_feeds")),
    )
    op.create_index("uq_calendar_feeds_token_hash", "calendar_feeds", ["token_hash"], unique=True)
    op.create_index("uq_calendar_feeds_active", "calendar_feeds", ["institution_id", "user_id"], unique=True,
                    postgresql_where=sa.text("revoked_at IS NULL"))

    owner = "institution_id = app_current_tenant() AND user_id = app_current_user()"
    by_token = "token_hash = NULLIF(current_setting('app.feed_token_hash', true), '')"
    op.execute("ALTER TABLE calendar_feeds ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE calendar_feeds FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY calendar_feeds_select ON calendar_feeds FOR SELECT USING (({owner}) OR {by_token})")
    op.execute(f"CREATE POLICY calendar_feeds_insert ON calendar_feeds FOR INSERT WITH CHECK ({owner})")
    op.execute(f"CREATE POLICY calendar_feeds_update ON calendar_feeds FOR UPDATE USING (({owner}) OR {by_token}) WITH CHECK (({owner}) OR {by_token})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON calendar_feeds TO {_app_role()}")


def downgrade() -> None:
    op.drop_index("uq_calendar_feeds_active", table_name="calendar_feeds", postgresql_where=sa.text("revoked_at IS NULL"))
    op.drop_index("uq_calendar_feeds_token_hash", table_name="calendar_feeds")
    op.drop_table("calendar_feeds")
