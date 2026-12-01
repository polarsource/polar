"""add refresh token family

Revision ID: 91b3e60e752c
Revises: f1ea578361f3
"""

import sqlalchemy as sa
from alembic import op

revision = "91b3e60e752c"
down_revision = "f1ea578361f3"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None

FAMILY_INDEX = "ix_oauth2_tokens_refresh_token_family_id"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "oauth2_tokens",
        sa.Column("refresh_token_family_id", sa.Uuid()),
        if_not_exists=True,
    )
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                FAMILY_INDEX,
                table_name="oauth2_tokens",
                if_exists=True,
                postgresql_concurrently=True,
            )
            op.create_index(
                FAMILY_INDEX,
                "oauth2_tokens",
                ["refresh_token_family_id"],
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    op.drop_column("oauth2_tokens", "refresh_token_family_id")
