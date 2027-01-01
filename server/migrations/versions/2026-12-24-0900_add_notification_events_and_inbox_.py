"""add notification events and inbox columns

Revision ID: 2ff5e321b3a9
Revises: 2468369c383c
Create Date: 2026-12-24 09:00:00.000000

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "2ff5e321b3a9"
down_revision = "2468369c383c"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "notification_events",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("dedup_key", sa.String(), nullable=False),
        sa.Column("is_free_product", sa.Boolean(), nullable=False),
        sa.Column("dispatched_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("notification_events_organization_id_fkey"),
            ondelete="cascade",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("notification_events_pkey")),
    )
    op.create_index(
        op.f("ix_notification_events_created_at"),
        "notification_events",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notification_events_deleted_at"),
        "notification_events",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        "ix_notification_events_organization_id_type_dedup_key",
        "notification_events",
        ["organization_id", "type", "dedup_key"],
        unique=True,
    )
    op.execute(
        "ALTER TABLE notifications "
        "ADD COLUMN event_id UUID REFERENCES notification_events(id) ON DELETE CASCADE, "
        "ADD COLUMN organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE, "
        "ADD COLUMN read_at TIMESTAMP WITH TIME ZONE"
    )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_column("notifications", "read_at")
    op.drop_column("notifications", "organization_id")
    op.drop_column("notifications", "event_id")
    op.drop_index(
        "ix_notification_events_organization_id_type_dedup_key",
        table_name="notification_events",
    )
    op.drop_index(
        op.f("ix_notification_events_deleted_at"), table_name="notification_events"
    )
    op.drop_index(
        op.f("ix_notification_events_created_at"), table_name="notification_events"
    )
    op.drop_table("notification_events")
