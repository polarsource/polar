"""Allow unmatched payment retry alert decisions

Revision ID: 5b1d7e2c9a40
Revises: c89f3318aad9
Create Date: 2026-12-07 11:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "5b1d7e2c9a40"
down_revision = "c89f3318aad9"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.alter_column(
        "payment_retry_alert_decisions",
        "declined_payment_id",
        existing_type=sa.Uuid(),
        nullable=True,
    )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(
        "DELETE FROM payment_retry_alert_decisions WHERE declined_payment_id IS NULL"
    )
    op.alter_column(
        "payment_retry_alert_decisions",
        "declined_payment_id",
        existing_type=sa.Uuid(),
        nullable=False,
    )
