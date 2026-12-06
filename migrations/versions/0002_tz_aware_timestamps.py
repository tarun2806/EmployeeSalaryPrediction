"""timezone-aware timestamps on PostgreSQL

Pre-existing PostgreSQL databases were created with TIMESTAMP WITHOUT TIME
ZONE columns. Convert them to TIMESTAMP WITH TIME ZONE, interpreting stored
values as UTC (which is what the application always wrote).

SQLite needs no equivalent: the dialect stores datetimes as strings and
does not enforce column types, so timezone-aware binds already round-trip
consistently. This migration is a no-op on SQLite.

Revision ID: 0002_tz_aware
Revises: 9383594ef845
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_tz_aware"
down_revision = "9383594ef845"
branch_labels = None
depends_on = None

# (table, column) pairs that hold UTC timestamps.
TS_COLUMNS = [
    ("organizations", "created_at"),
    ("users", "created_at"),
    ("users", "last_login_at"),
    ("organization_memberships", "created_at"),
    ("sessions", "created_at"),
    ("sessions", "expires_at"),
    ("sessions", "last_seen_at"),
    ("audit_events", "timestamp"),
    ("history", "timestamp"),
    ("bulk_jobs", "created_at"),
    ("bulk_jobs", "expires_at"),
]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table, col in TS_COLUMNS:
        op.alter_column(
            table, col,
            type_=postgresql.TIMESTAMP(timezone=True),
            postgresql_using=f"{col} AT TIME ZONE 'UTC'",
            existing_type=postgresql.TIMESTAMP(timezone=False),
            existing_nullable=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    for table, col in TS_COLUMNS:
        op.alter_column(
            table, col,
            type_=postgresql.TIMESTAMP(timezone=False),
            postgresql_using=f"{col} AT TIME ZONE 'UTC'",
            existing_type=postgresql.TIMESTAMP(timezone=True),
            existing_nullable=True,
        )
