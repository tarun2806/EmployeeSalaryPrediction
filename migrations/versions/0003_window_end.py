"""rename rate_limits.window to window_end

WINDOW is a reserved word in PostgreSQL — the rate limiter's INSERT failed
with a syntax error and failed closed, which would have made every API request
return 429 on a real PostgreSQL deployment. SQLite tolerated the name, so the
bug only surfaced under real PostgreSQL testing (Phase 6).

The column stores the window-END epoch second; window_end is also the clearer
name. Idempotent: skips when the legacy column is already absent (e.g. a
database created by create_all between code deploys).

Revision ID: 0003_window_end
Revises: 0002_tz_aware
"""
from alembic import op
from sqlalchemy import inspect

revision = "0003_window_end"
down_revision = "0002_tz_aware"
branch_labels = None
depends_on = None


def _cols():
    return {c["name"] for c in inspect(op.get_bind()).get_columns("rate_limits")}


def upgrade():
    cols = _cols()
    if "window" not in cols:
        if "window_end" not in cols:
            raise RuntimeError("rate_limits has neither 'window' nor 'window_end'")
        return  # already renamed (create_all raced ahead of migrations)
    with op.batch_alter_table("rate_limits") as batch_op:
        batch_op.alter_column("window", new_column_name="window_end")


def downgrade():
    cols = _cols()
    if "window_end" not in cols:
        return
    with op.batch_alter_table("rate_limits") as batch_op:
        batch_op.alter_column("window_end", new_column_name="window")
