"""add backoffice notes

Revision ID: 48cdc9fc3f10
Revises: 015300096150
Create Date: 2026-12-09 18:04:48.452653

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "48cdc9fc3f10"
down_revision = "015300096150"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "backoffice_notes",
        sa.Column("organization_id", sa.Uuid(), nullable=True),
        sa.Column("feedback_id", sa.Uuid(), nullable=True),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("modified_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "num_nonnulls(organization_id, feedback_id) = 1",
            name=op.f("backoffice_notes_single_subject_check"),
        ),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["backoffice_users.id"],
            name=op.f("backoffice_notes_author_id_fkey"),
            ondelete="set null",
        ),
        sa.ForeignKeyConstraint(
            ["feedback_id"],
            ["feedbacks.id"],
            name=op.f("backoffice_notes_feedback_id_fkey"),
            ondelete="cascade",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("backoffice_notes_organization_id_fkey"),
            ondelete="cascade",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("backoffice_notes_pkey")),
    )
    op.create_index(
        op.f("ix_backoffice_notes_created_at"),
        "backoffice_notes",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_backoffice_notes_deleted_at"),
        "backoffice_notes",
        ["deleted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_backoffice_notes_feedback_id"),
        "backoffice_notes",
        ["feedback_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_backoffice_notes_organization_id"),
        "backoffice_notes",
        ["organization_id"],
        unique=False,
    )


def downgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    # CREATE INDEX CONCURRENTLY needs its own, far larger timeout -- see ADR-0006.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_index(
        op.f("ix_backoffice_notes_organization_id"), table_name="backoffice_notes"
    )
    op.drop_index(
        op.f("ix_backoffice_notes_feedback_id"), table_name="backoffice_notes"
    )
    op.drop_index(op.f("ix_backoffice_notes_deleted_at"), table_name="backoffice_notes")
    op.drop_index(op.f("ix_backoffice_notes_created_at"), table_name="backoffice_notes")
    op.drop_table("backoffice_notes")
