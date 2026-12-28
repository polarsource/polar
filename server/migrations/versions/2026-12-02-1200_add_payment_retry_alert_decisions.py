"""Add payment_retry_alert_decisions

Revision ID: 24e67a6836d5
Revises: 91b3e60e752c
Create Date: 2026-12-02 12:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "24e67a6836d5"
down_revision = "91b3e60e752c"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "payment_retry_alert_decisions",
        sa.Column("alert_id", sa.String(), nullable=False),
        sa.Column("skip_reason", sa.String(), nullable=True),
        sa.Column("declined_payment_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["declined_payment_id"],
            ["payments.id"],
            name=op.f("payment_retry_alert_decisions_declined_payment_id_fkey"),
            ondelete="restrict",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("payment_retry_alert_decisions_order_id_fkey"),
            ondelete="restrict",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("payment_retry_alert_decisions_pkey")),
        sa.UniqueConstraint(
            "alert_id", name=op.f("payment_retry_alert_decisions_alert_id_key")
        ),
    )
    op.create_index(
        op.f("ix_payment_retry_alert_decisions_created_at"),
        "payment_retry_alert_decisions",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_payment_retry_alert_decisions_deleted_at"),
        "payment_retry_alert_decisions",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_payment_retry_alert_decisions_declined_payment_id"),
        "payment_retry_alert_decisions",
        ["declined_payment_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_payment_retry_alert_decisions_order_id"),
        "payment_retry_alert_decisions",
        ["order_id"],
        unique=False,
    )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_table("payment_retry_alert_decisions")
