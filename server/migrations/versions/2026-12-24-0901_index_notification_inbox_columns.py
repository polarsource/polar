"""index notification inbox columns

Revision ID: b9def5f8937f
Revises: 2ff5e321b3a9
Create Date: 2026-12-24 09:01:00.000000

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "b9def5f8937f"
down_revision = "2ff5e321b3a9"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


TABLE = "notifications"
EVENT_INDEX = "ix_notifications_event_id_user_id"
UNREAD_INDEX = "ix_notifications_user_id_created_at_unread"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                EVENT_INDEX,
                table_name=TABLE,
                postgresql_concurrently=True,
                if_exists=True,
            )
            op.create_index(
                EVENT_INDEX,
                TABLE,
                ["event_id", "user_id"],
                unique=True,
                postgresql_where=sa.text("event_id IS NOT NULL"),
                postgresql_concurrently=True,
            )
            op.drop_index(
                UNREAD_INDEX,
                table_name=TABLE,
                postgresql_concurrently=True,
                if_exists=True,
            )
            op.create_index(
                UNREAD_INDEX,
                TABLE,
                ["user_id", "created_at"],
                postgresql_where=sa.text("read_at IS NULL"),
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                UNREAD_INDEX,
                table_name=TABLE,
                postgresql_concurrently=True,
                if_exists=True,
            )
            op.drop_index(
                EVENT_INDEX,
                table_name=TABLE,
                postgresql_concurrently=True,
                if_exists=True,
            )
        finally:
            op.execute("RESET lock_timeout")
