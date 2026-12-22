"""add reauth policy to authentication sessions

Revision ID: 9fa2ab974834
Revises: 7de24cc68512
Create Date: 2026-12-21 10:03:00.494883

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "9fa2ab974834"
down_revision = "7de24cc68512"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


TABLES = (
    "authentication_sessions",
    "backoffice_authentication_sessions",
    "customer_session_authentication_sessions",
)
LEGACY_COLUMNS = ("step", "authentication_method_references", "used_factors")


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table in TABLES:
        for column in ("verified_factors", "pending_factors"):
            op.add_column(table, sa.Column(column, postgresql.JSONB, nullable=True))
        for column in LEGACY_COLUMNS:
            op.alter_column(table, column, nullable=True)


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table in TABLES:
        op.execute(f"DELETE FROM {table} WHERE step IS NULL")
        for column in LEGACY_COLUMNS:
            op.alter_column(table, column, nullable=False)
        op.drop_column(table, "pending_factors")
        op.drop_column(table, "verified_factors")
