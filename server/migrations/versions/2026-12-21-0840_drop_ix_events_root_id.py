"""drop ix_events_root_id

Revision ID: 0f94ea6cc631
Revises: 8bb34cdde0eb
Create Date: 2026-12-21 08:40:00.000000

"""

from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "0f94ea6cc631"
down_revision = "8bb34cdde0eb"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                "ix_events_root_id",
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
                "ix_events_root_id",
                table_name="events",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.create_index(
                "ix_events_root_id",
                "events",
                ["root_id"],
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")
