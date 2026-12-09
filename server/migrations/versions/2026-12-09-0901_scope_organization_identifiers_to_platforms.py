"""Scope organization identifiers to platforms

Revision ID: 015300096150
Revises: 9b4e1d7c2a58
Create Date: 2026-12-08 11:03:02.577795

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "015300096150"
down_revision = "9b4e1d7c2a58"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "organizations", sa.Column("platform_id", sa.Uuid()), if_not_exists=True
    )
    op.add_column(
        "organizations", sa.Column("external_id", sa.String()), if_not_exists=True
    )
    op.drop_constraint(
        "organizations_platform_id_fkey", "organizations", if_exists=True
    )
    op.create_foreign_key(
        "organizations_platform_id_fkey",
        "organizations",
        "platforms",
        ["platform_id"],
        ["id"],
        postgresql_not_valid=True,
    )

    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            for column in ("slug", "external_id"):
                index = f"ix_organizations_platform_id_{column}"
                op.drop_index(index, postgresql_concurrently=True, if_exists=True)
                op.create_index(
                    index,
                    "organizations",
                    ["platform_id", column],
                    unique=True,
                    postgresql_where=sa.text(f"{column} IS NOT NULL"),
                    postgresql_nulls_not_distinct=True,
                    postgresql_concurrently=True,
                )
        finally:
            op.execute("RESET lock_timeout")

    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(
        "ALTER TABLE organizations VALIDATE CONSTRAINT organizations_platform_id_fkey"
    )
    op.alter_column("organizations", "name", nullable=True)
    op.alter_column("organizations", "slug", nullable=True)
    op.drop_constraint("organizations_slug_key", "organizations", type_="unique")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                "organizations_slug_key", postgresql_concurrently=True, if_exists=True
            )
            op.create_index(
                "organizations_slug_key",
                "organizations",
                ["slug"],
                unique=True,
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")

    op.execute("SET LOCAL lock_timeout = '5s'")
    op.alter_column("organizations", "name", nullable=False)
    op.alter_column("organizations", "slug", nullable=False)
    op.execute(
        "ALTER TABLE organizations ADD CONSTRAINT organizations_slug_key UNIQUE USING INDEX organizations_slug_key"
    )
    op.drop_column("organizations", "external_id")
    op.drop_column("organizations", "platform_id")
