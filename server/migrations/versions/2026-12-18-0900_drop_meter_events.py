"""drop meter_events

Revision ID: 53f961f6b379
Revises: 1e88e98bdada
Create Date: 2026-12-17 14:38:31.307759

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "53f961f6b379"
down_revision = "1e88e98bdada"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


FOREIGN_KEYS = (
    "meter_events_customer_id_fkey",
    "meter_events_event_id_fkey",
    "meter_events_meter_id_fkey",
    "meter_events_organization_id_fkey",
)


def upgrade() -> None:
    # One transaction per FK, so only one referenced table is ACCESS EXCLUSIVE-locked at a time.
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        try:
            for constraint in FOREIGN_KEYS:
                op.drop_constraint(
                    constraint, "meter_events", type_="foreignkey", if_exists=True
                )
            op.drop_table("meter_events", if_exists=True)
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "meter_events",
        sa.Column("meter_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("event_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column("customer_id", sa.UUID(), autoincrement=False, nullable=True),
        sa.Column(
            "external_customer_id", sa.VARCHAR(), autoincrement=False, nullable=True
        ),
        sa.Column("organization_id", sa.UUID(), autoincrement=False, nullable=False),
        sa.Column(
            "ingested_at",
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=False,
        ),
        sa.Column(
            "timestamp",
            postgresql.TIMESTAMP(timezone=True),
            autoincrement=False,
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.id"],
            name=op.f("meter_events_customer_id_fkey"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["events.id"],
            name=op.f("meter_events_event_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["meter_id"],
            ["meters.id"],
            name=op.f("meter_events_meter_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("meter_events_organization_id_fkey"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("meter_id", "event_id", name=op.f("meter_events_pkey")),
    )
    op.create_index(
        op.f("ix_meter_events_meter_timestamp"),
        "meter_events",
        ["meter_id", "timestamp"],
        unique=False,
    )
    op.create_index(
        op.f("ix_meter_events_meter_ingested"),
        "meter_events",
        ["meter_id", "ingested_at", "event_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_meter_events_meter_external_customer_ingested"),
        "meter_events",
        ["meter_id", "external_customer_id", "ingested_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_meter_events_meter_customer_ingested"),
        "meter_events",
        ["meter_id", "customer_id", "ingested_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_meter_events_event_id"), "meter_events", ["event_id"], unique=False
    )
