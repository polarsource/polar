"""set default zero on customer_meters unit columns

Revision ID: e754b264e231
Revises: 3e051abe7b8e
Create Date: 2026-12-22 11:28:39.683193

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "e754b264e231"
down_revision = "3e051abe7b8e"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    for column_name in ("consumed_units", "credited_units", "balance"):
        op.alter_column(
            "customer_meters",
            column_name,
            existing_type=sa.Numeric(),
            existing_nullable=False,
            server_default=sa.text("0"),
        )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    for column_name in ("consumed_units", "credited_units", "balance"):
        op.alter_column(
            "customer_meters",
            column_name,
            existing_type=sa.Numeric(),
            existing_nullable=False,
            server_default=None,
        )
