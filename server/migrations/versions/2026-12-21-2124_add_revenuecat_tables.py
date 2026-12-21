"""add revenuecat tables

Revision ID: eab030fb9ef9
Revises: 7de24cc68512
Create Date: 2026-12-21 21:24:08.712154

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "eab030fb9ef9"
down_revision = "7de24cc68512"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "revenuecat_integrations",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column(
            "api_key_encrypted",
            sa.Text(),
            nullable=False,
        ),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_error_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("revenuecat_integrations_organization_id_fkey"),
            ondelete="cascade",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("revenuecat_integrations_pkey")),
        sa.UniqueConstraint(
            "organization_id", name=op.f("revenuecat_integrations_organization_id_key")
        ),
    )
    op.create_index(
        op.f("ix_revenuecat_integrations_created_at"),
        "revenuecat_integrations",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_revenuecat_integrations_deleted_at"),
        "revenuecat_integrations",
        ["deleted_at"],
        unique=False,
    )
    op.create_table(
        "revenuecat_subscriptions",
        sa.Column("integration_id", sa.Uuid(), nullable=False),
        sa.Column("subscription_id", sa.Uuid(), nullable=False),
        sa.Column("app_user_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("source_period_start", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("period_start", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("period_end", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("auto_renewal_status", sa.String(length=32), nullable=False),
        sa.Column("reported_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["integration_id"],
            ["revenuecat_integrations.id"],
            name=op.f("revenuecat_subscriptions_integration_id_fkey"),
            ondelete="cascade",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscriptions.id"],
            name=op.f("revenuecat_subscriptions_subscription_id_fkey"),
            ondelete="cascade",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("revenuecat_subscriptions_pkey")),
        sa.UniqueConstraint(
            "subscription_id", name=op.f("revenuecat_subscriptions_subscription_id_key")
        ),
    )
    op.create_index(
        op.f("ix_revenuecat_subscriptions_created_at"),
        "revenuecat_subscriptions",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_revenuecat_subscriptions_deleted_at"),
        "revenuecat_subscriptions",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_revenuecat_subscriptions_integration_id"),
        "revenuecat_subscriptions",
        ["integration_id"],
        unique=False,
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_index(
        op.f("ix_revenuecat_subscriptions_integration_id"),
        table_name="revenuecat_subscriptions",
    )
    op.drop_index(
        op.f("ix_revenuecat_subscriptions_deleted_at"),
        table_name="revenuecat_subscriptions",
    )
    op.drop_index(
        op.f("ix_revenuecat_subscriptions_created_at"),
        table_name="revenuecat_subscriptions",
    )
    op.drop_table("revenuecat_subscriptions")
    op.drop_index(
        op.f("ix_revenuecat_integrations_deleted_at"),
        table_name="revenuecat_integrations",
    )
    op.drop_index(
        op.f("ix_revenuecat_integrations_created_at"),
        table_name="revenuecat_integrations",
    )
    op.drop_table("revenuecat_integrations")
