"""Drop customer_seats.customer_id

Revision ID: 3f8b2d6c1e4a
Revises: 5c7e2f1a9b3d
Create Date: 2026-12-04 12:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "3f8b2d6c1e4a"
down_revision = "5c7e2f1a9b3d"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_column("customer_seats", "customer_id")


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "customer_seats",
        sa.Column("customer_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        op.f("customer_seats_customer_id_fkey"),
        "customer_seats",
        "customers",
        ["customer_id"],
        ["id"],
        ondelete="set null",
        postgresql_not_valid=True,
    )

    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.create_index(
                op.f("ix_customer_seats_customer_id"),
                "customer_seats",
                ["customer_id"],
                unique=False,
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")
