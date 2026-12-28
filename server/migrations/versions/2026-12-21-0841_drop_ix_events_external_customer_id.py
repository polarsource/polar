"""drop ix_events_external_customer_id

Revision ID: 432b9d62e0de
Revises: 0f94ea6cc631
Create Date: 2026-12-21 08:41:00.000000

"""

from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "432b9d62e0de"
down_revision = "0f94ea6cc631"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                "ix_events_external_customer_id",
                table_name="events",
                if_exists=True,
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                "ix_events_external_customer_id",
                table_name="events",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.create_index(
                "ix_events_external_customer_id",
                "events",
                ["external_customer_id"],
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")
