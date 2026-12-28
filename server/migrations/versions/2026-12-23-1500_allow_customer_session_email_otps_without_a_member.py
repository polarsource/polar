"""allow customer session email OTPs without a member

Revision ID: 20bd2a023031
Revises: 9b2c4e8ec728
Create Date: 2026-12-23 10:56:02.461789

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "20bd2a023031"
down_revision = "9b2c4e8ec728"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.alter_column(
        "customer_session_email_otps",
        "identity_id",
        existing_type=sa.UUID(),
        nullable=True,
    )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    # Pending codes without a member cannot be used by the previous login flow.
    op.execute("DELETE FROM customer_session_email_otps WHERE identity_id IS NULL")
    op.alter_column(
        "customer_session_email_otps",
        "identity_id",
        existing_type=sa.UUID(),
        nullable=False,
    )
