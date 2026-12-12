"""Add backoffice user items

Revision ID: 30ad1f89d311
Revises: 015300096150
Create Date: 2026-12-11 10:00:00.000000

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "30ad1f89d311"
down_revision = "015300096150"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "backoffice_user_items",
        sa.Column("backoffice_user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["backoffice_user_id"],
            ["backoffice_users.id"],
            name=op.f("backoffice_user_items_backoffice_user_id_fkey"),
            ondelete="cascade",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("backoffice_user_items_pkey")),
        sa.UniqueConstraint(
            "backoffice_user_id",
            "kind",
            "key",
            name=op.f("backoffice_user_items_backoffice_user_id_kind_key_key"),
        ),
    )
    op.create_index(
        op.f("ix_backoffice_user_items_created_at"),
        "backoffice_user_items",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_backoffice_user_items_deleted_at"),
        "backoffice_user_items",
        ["deleted_at"],
        unique=False,
    )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_index(
        op.f("ix_backoffice_user_items_deleted_at"), table_name="backoffice_user_items"
    )
    op.drop_index(
        op.f("ix_backoffice_user_items_created_at"), table_name="backoffice_user_items"
    )
    op.drop_table("backoffice_user_items")
