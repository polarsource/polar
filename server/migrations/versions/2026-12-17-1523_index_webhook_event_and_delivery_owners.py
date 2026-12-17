"""index webhook event and delivery owners

Revision ID: e8bb55326172
Revises: dd5be5e1e342
Create Date: 2026-12-17 15:22:31.748103

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "e8bb55326172"
down_revision = "dd5be5e1e342"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


EVENT_INDEX = "ix_webhook_events_organization_id"
DELIVERY_INDEX = "ix_webhook_deliveries_platform_id_created_at"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                EVENT_INDEX,
                table_name="webhook_events",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.create_index(
                EVENT_INDEX,
                "webhook_events",
                ["organization_id"],
                postgresql_concurrently=True,
            )
            op.drop_index(
                DELIVERY_INDEX,
                table_name="webhook_deliveries",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.create_index(
                DELIVERY_INDEX,
                "webhook_deliveries",
                ["platform_id", "created_at"],
                postgresql_where=sa.text("platform_id IS NOT NULL"),
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                DELIVERY_INDEX,
                table_name="webhook_deliveries",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.drop_index(
                EVENT_INDEX,
                table_name="webhook_events",
                if_exists=True,
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")
