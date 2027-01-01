"""index customer lookups for discount redemptions

Revision ID: ca96698c471e
Revises: 3e051abe7b8e
Create Date: 2026-12-23 14:03:17.904189

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "ca96698c471e"
down_revision = "3e051abe7b8e"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


INDEXES = (
    (
        "ix_checkouts_customer_email_lookup",
        "checkouts",
        [
            sa.literal_column(
                "translate(split_part(split_part(lower(customer_email), '@', 1), '+', 1), '.-_', '')"
            ),
            sa.literal_column("split_part(lower(customer_email), '@', 2)"),
        ],
    ),
    (
        "ix_customers_email_lookup",
        "customers",
        [
            sa.literal_column(
                "translate(split_part(split_part(lower(email), '@', 1), '+', 1), '.-_', '')"
            ),
            sa.literal_column("split_part(lower(email), '@', 2)"),
        ],
    ),
    (
        "ix_payments_method_fingerprint",
        "payments",
        [sa.literal_column("(method_metadata ->> 'fingerprint')")],
    ),
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            for name, table, expressions in INDEXES:
                op.drop_index(
                    name, table_name=table, postgresql_concurrently=True, if_exists=True
                )
                op.create_index(name, table, expressions, postgresql_concurrently=True)
                # Collect expression statistics before the first discount lookup.
                op.execute(f"ANALYZE {table}")
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            for name, table, _ in reversed(INDEXES):
                op.drop_index(
                    name, table_name=table, postgresql_concurrently=True, if_exists=True
                )
        finally:
            op.execute("RESET lock_timeout")
