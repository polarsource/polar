"""Add subscription_updates.catalog_migration_id

Revision ID: 5481f4fcb453
Revises: 48cdc9fc3f10
Create Date: 2026-12-10 18:57:36.571042

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "5481f4fcb453"
down_revision = "48cdc9fc3f10"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None

TABLE = "subscription_updates"
COLUMN = "catalog_migration_id"
INDEX = "ix_subscription_updates_catalog_migration_id"
FOREIGN_KEY = "subscription_updates_catalog_migration_id_fkey"


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        TABLE, sa.Column(COLUMN, sa.Uuid(), nullable=True), if_not_exists=True
    )
    op.drop_constraint(FOREIGN_KEY, TABLE, type_="foreignkey", if_exists=True)
    op.create_foreign_key(
        FOREIGN_KEY,
        TABLE,
        "catalog_migrations",
        [COLUMN],
        ["id"],
        ondelete="set null",
        postgresql_not_valid=True,
    )
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                INDEX, table_name=TABLE, postgresql_concurrently=True, if_exists=True
            )
            op.create_index(INDEX, TABLE, [COLUMN], postgresql_concurrently=True)
            op.execute("SET lock_timeout = '5s'")
            op.execute(f"ALTER TABLE {TABLE} VALIDATE CONSTRAINT {FOREIGN_KEY}")
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_column(TABLE, COLUMN)
