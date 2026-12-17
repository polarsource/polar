"""add organization to webhook events and platform to deliveries

Revision ID: dd5be5e1e342
Revises: 8477805f1514
Create Date: 2026-12-17 15:22:16.190205

"""

from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "dd5be5e1e342"
down_revision = "8477805f1514"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(
        "ALTER TABLE webhook_deliveries ADD COLUMN platform_id UUID "
        "REFERENCES platforms(id) ON DELETE CASCADE"
    )
    op.execute(
        "ALTER TABLE webhook_events ADD COLUMN organization_id UUID "
        "REFERENCES organizations(id) ON DELETE CASCADE"
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_column("webhook_events", "organization_id")
    op.drop_column("webhook_deliveries", "platform_id")
