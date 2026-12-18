"""index platform webhook endpoints

Revision ID: ee4cf870b81b
Revises: 9cd5051bf216
Create Date: 2026-12-17 15:24:35.750686

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "ee4cf870b81b"
down_revision = "9cd5051bf216"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


PLATFORM_INDEX = "ix_webhook_endpoints_platform_id"
EXTERNAL_INDEX = "ix_webhook_endpoints_platform_id_external_id"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.execute(
                "ALTER TABLE webhook_endpoints VALIDATE CONSTRAINT webhook_endpoints_single_owner_check"
            )
            op.drop_index(
                PLATFORM_INDEX,
                table_name="webhook_endpoints",
                postgresql_concurrently=True,
                if_exists=True,
            )
            op.create_index(
                PLATFORM_INDEX,
                "webhook_endpoints",
                ["platform_id"],
                postgresql_concurrently=True,
            )
            op.drop_index(
                EXTERNAL_INDEX,
                table_name="webhook_endpoints",
                postgresql_concurrently=True,
                if_exists=True,
            )
            op.create_index(
                EXTERNAL_INDEX,
                "webhook_endpoints",
                ["platform_id", "external_id"],
                unique=True,
                postgresql_where=sa.text(
                    "deleted_at IS NULL AND external_id IS NOT NULL AND platform_id IS NOT NULL"
                ),
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            for index in (EXTERNAL_INDEX, PLATFORM_INDEX):
                op.drop_index(
                    index,
                    table_name="webhook_endpoints",
                    postgresql_concurrently=True,
                    if_exists=True,
                )
        finally:
            op.execute("RESET lock_timeout")
