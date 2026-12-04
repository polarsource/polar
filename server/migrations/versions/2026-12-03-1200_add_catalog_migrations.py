"""Add catalog_migrations

Revision ID: 5c7e2f1a9b3d
Revises: ac752bf0a98d
Create Date: 2026-12-03 12:00:00.000000

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "5c7e2f1a9b3d"
down_revision = "ac752bf0a98d"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "catalog_migrations",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("catalog_id", sa.Uuid(), nullable=False),
        sa.Column("customer_ids", postgresql.ARRAY(sa.Uuid()), nullable=True),
        sa.Column("subscriptions_count", sa.Integer(), nullable=False),
        sa.Column("customers_count", sa.Integer(), nullable=False),
        sa.Column("last_subscription_id", sa.Uuid(), nullable=True),
        sa.Column(
            "subscriptions_completed_at", sa.TIMESTAMP(timezone=True), nullable=True
        ),
        sa.Column("last_customer_id", sa.Uuid(), nullable=True),
        sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["catalog_id"],
            ["catalogs.id"],
            name=op.f("catalog_migrations_catalog_id_fkey"),
            ondelete="restrict",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("catalog_migrations_organization_id_fkey"),
            ondelete="cascade",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("catalog_migrations_pkey")),
    )
    op.create_index(
        op.f("ix_catalog_migrations_catalog_id"),
        "catalog_migrations",
        ["catalog_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_catalog_migrations_created_at"),
        "catalog_migrations",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_catalog_migrations_deleted_at"),
        "catalog_migrations",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_catalog_migrations_organization_id"),
        "catalog_migrations",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_catalog_migrations_organization_id_running",
        "catalog_migrations",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("completed_at IS NULL AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_catalog_migrations_organization_id_running",
        table_name="catalog_migrations",
        postgresql_where=sa.text("completed_at IS NULL AND deleted_at IS NULL"),
    )
    op.drop_index(
        op.f("ix_catalog_migrations_organization_id"), table_name="catalog_migrations"
    )
    op.drop_index(
        op.f("ix_catalog_migrations_deleted_at"), table_name="catalog_migrations"
    )
    op.drop_index(
        op.f("ix_catalog_migrations_created_at"), table_name="catalog_migrations"
    )
    op.drop_index(
        op.f("ix_catalog_migrations_catalog_id"), table_name="catalog_migrations"
    )
    op.drop_table("catalog_migrations")
