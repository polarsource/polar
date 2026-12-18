"""require webhook event organization

Revision ID: 1e88e98bdada
Revises: e8bb55326172
Create Date: 2026-12-17 15:23:27.125030

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "1e88e98bdada"
down_revision = "e8bb55326172"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


CHECK_CONSTRAINT_NAME = "webhook_events_organization_id_not_null"


def upgrade() -> None:
    # A plain SET NOT NULL scans the whole table under ACCESS EXCLUSIVE.
    # Instead, validate a NOT VALID check constraint, which only takes
    # SHARE UPDATE EXCLUSIVE and doesn't block reads or writes. SET NOT NULL
    # then trusts the validated constraint and skips the scan.
    # Autocommit releases the ACCESS EXCLUSIVE lock taken by ADD CONSTRAINT
    # before VALIDATE scans the table; one transaction would hold it throughout.
    with op.get_context().autocommit_block():
        try:
            op.execute("SET lock_timeout = '5s'")
            op.execute(
                f"ALTER TABLE webhook_events "
                f"DROP CONSTRAINT IF EXISTS {CHECK_CONSTRAINT_NAME}"
            )
            op.execute(
                f"ALTER TABLE webhook_events ADD CONSTRAINT {CHECK_CONSTRAINT_NAME} "
                f"CHECK (organization_id IS NOT NULL) NOT VALID"
            )

            op.execute(
                "UPDATE webhook_events AS event SET organization_id = endpoint.organization_id "
                "FROM webhook_endpoints AS endpoint "
                "WHERE event.webhook_endpoint_id = endpoint.id AND event.organization_id IS NULL"
            )
            op.execute("SET lock_timeout = '5min'")
            op.execute(
                f"ALTER TABLE webhook_events "
                f"VALIDATE CONSTRAINT {CHECK_CONSTRAINT_NAME}"
            )

            op.execute("SET lock_timeout = '5s'")
            op.execute(
                "ALTER TABLE webhook_events ALTER COLUMN organization_id SET NOT NULL"
            )
            op.execute(
                f"ALTER TABLE webhook_events DROP CONSTRAINT {CHECK_CONSTRAINT_NAME}"
            )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("ALTER TABLE webhook_events ALTER COLUMN organization_id DROP NOT NULL")
