"""Add chargeback_stop_alert_decisions

Revision ID: be466a56ca24
Revises: 7f6a98efb3e1
Create Date: 2026-12-16 15:34:18.933434

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "be466a56ca24"
down_revision = "7f6a98efb3e1"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "chargeback_stop_alert_decisions",
        sa.Column("request_id", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("alert_network_id", sa.String(), nullable=False),
        sa.Column("is_test", sa.Boolean(), nullable=False),
        sa.Column("action", sa.String(), nullable=True),
        sa.Column("fallback_reason", sa.String(), nullable=True),
        sa.Column("amount_in_usd", sa.BigInteger(), nullable=True),
        sa.Column("transaction_amount", sa.BigInteger(), nullable=True),
        sa.Column("transaction_currency", sa.String(length=3), nullable=True),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("chargeback_stop_alert_decisions_organization_id_fkey"),
            ondelete="restrict",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("chargeback_stop_alert_decisions_payment_id_fkey"),
            ondelete="restrict",
        ),
        sa.PrimaryKeyConstraint(
            "id", name=op.f("chargeback_stop_alert_decisions_pkey")
        ),
        sa.UniqueConstraint(
            "request_id", name=op.f("chargeback_stop_alert_decisions_request_id_key")
        ),
    )
    op.create_index(
        op.f("ix_chargeback_stop_alert_decisions_alert_network_id"),
        "chargeback_stop_alert_decisions",
        ["alert_network_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chargeback_stop_alert_decisions_created_at"),
        "chargeback_stop_alert_decisions",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chargeback_stop_alert_decisions_deleted_at"),
        "chargeback_stop_alert_decisions",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chargeback_stop_alert_decisions_organization_id"),
        "chargeback_stop_alert_decisions",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chargeback_stop_alert_decisions_payment_id"),
        "chargeback_stop_alert_decisions",
        ["payment_id"],
        unique=False,
    )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_table("chargeback_stop_alert_decisions")
