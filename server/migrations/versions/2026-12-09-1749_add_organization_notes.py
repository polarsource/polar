"""add organization notes

Revision ID: a0753c0a376d
Revises: 015300096150
Create Date: 2026-12-09 17:49:25.087506

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "a0753c0a376d"
down_revision = "015300096150"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "organization_notes",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["backoffice_users.id"],
            name=op.f("organization_notes_author_id_fkey"),
            ondelete="set null",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("organization_notes_organization_id_fkey"),
            ondelete="cascade",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("organization_notes_pkey")),
    )
    op.create_index(
        op.f("ix_organization_notes_created_at"),
        "organization_notes",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_notes_deleted_at"),
        "organization_notes",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_organization_notes_organization_id"),
        "organization_notes",
        ["organization_id"],
        unique=False,
    )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_index(
        op.f("ix_organization_notes_organization_id"), table_name="organization_notes"
    )
    op.drop_index(
        op.f("ix_organization_notes_deleted_at"), table_name="organization_notes"
    )
    op.drop_index(
        op.f("ix_organization_notes_created_at"), table_name="organization_notes"
    )
    op.drop_table("organization_notes")
