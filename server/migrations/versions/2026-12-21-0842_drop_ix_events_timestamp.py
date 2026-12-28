"""drop ix_events_timestamp

Revision ID: 9e1774bc4e8d
Revises: 432b9d62e0de
Create Date: 2026-12-21 08:42:00.000000

"""

from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "9e1774bc4e8d"
down_revision = "432b9d62e0de"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                "ix_events_timestamp",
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
                "ix_events_timestamp",
                table_name="events",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.create_index(
                "ix_events_timestamp",
                "events",
                ["timestamp"],
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")
