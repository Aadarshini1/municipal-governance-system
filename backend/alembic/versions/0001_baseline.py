"""baseline - marks schema.sql (Module 3) as the migration starting point

Revision ID: 0001_baseline
Revises:
Create Date: Module 3 - Database Design

This migration is intentionally a no-op. schema.sql is applied directly
(psql -f schema.sql) when provisioning a fresh database — it is NOT run
through Alembic. This revision file exists purely so that after applying
schema.sql, an operator runs:

    alembic stamp 0001_baseline

...which tells Alembic "the DB is already at this revision" without
re-running any DDL. All *subsequent* schema changes (like 0002) are real
Alembic migrations applied normally with `alembic upgrade head`.
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass  # no-op: schema.sql already created everything at this point


def downgrade() -> None:
    pass  # no-op: downgrading past baseline means dropping the DB entirely
