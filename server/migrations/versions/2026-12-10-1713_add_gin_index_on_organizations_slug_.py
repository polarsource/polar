"""add gin index on organizations slug_history

Revision ID: 8cfbcf21ab83
Revises: 015300096150
Create Date: 2026-12-10 17:13:53.630322

"""

from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "8cfbcf21ab83"
down_revision = "015300096150"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


INDEX_NAME = "ix_organizations_slug_history"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                INDEX_NAME,
                table_name="organizations",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.create_index(
                INDEX_NAME,
                "organizations",
                ["slug_history"],
                postgresql_using="gin",
                postgresql_ops={"slug_history": "jsonb_path_ops"},
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                INDEX_NAME,
                table_name="organizations",
                if_exists=True,
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")
