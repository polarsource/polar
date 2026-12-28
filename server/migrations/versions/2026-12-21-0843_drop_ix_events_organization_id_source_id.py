"""drop ix_events_organization_id_source_id

Revision ID: 87176e23bbe6
Revises: 9e1774bc4e8d
Create Date: 2026-12-21 08:43:00.000000

"""

from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "87176e23bbe6"
down_revision = "9e1774bc4e8d"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                "ix_events_organization_id_source_id",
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
                "ix_events_organization_id_source_id",
                table_name="events",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.create_index(
                "ix_events_organization_id_source_id",
                "events",
                ["organization_id", "source", "id"],
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")
