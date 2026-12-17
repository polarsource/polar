"""support platform webhook endpoints

Revision ID: 9cd5051bf216
Revises: 53f961f6b379
Create Date: 2026-12-17 15:24:21.033090

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "9cd5051bf216"
down_revision = "53f961f6b379"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(
        "ALTER TABLE webhook_endpoints ADD COLUMN platform_id UUID "
        "REFERENCES platforms(id) ON DELETE CASCADE"
    )
    op.create_check_constraint(
        "single_owner",
        "webhook_endpoints",
        "(organization_id IS NULL) <> (platform_id IS NULL)",
        postgresql_not_valid=True,
    )
    op.alter_column(
        "webhook_endpoints", "organization_id", existing_type=sa.UUID(), nullable=True
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.alter_column(
        "webhook_endpoints", "organization_id", existing_type=sa.UUID(), nullable=False
    )
    op.drop_constraint(
        op.f("webhook_endpoints_single_owner_check"), "webhook_endpoints", type_="check"
    )
    op.drop_column("webhook_endpoints", "platform_id")
