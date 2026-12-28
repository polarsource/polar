"""add payment recovery sessions

Revision ID: 7de24cc68512
Revises: 657d32b1d56d
Create Date: 2026-12-21 09:28:35.446985

"""

import sqlalchemy as sa
from alembic import op

revision = "7de24cc68512"
down_revision = "657d32b1d56d"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        "payment_recovery_sessions",
        sa.Column("token", sa.String(length=80), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("proof_nonce", sa.String(), nullable=False),
        sa.Column("proof_expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("payment_method_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["payment_method_id"],
            ["payment_methods.id"],
            name=op.f("payment_recovery_sessions_payment_method_id_fkey"),
            ondelete="cascade",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("payment_recovery_sessions_pkey")),
        sa.UniqueConstraint(
            "proof_nonce", name=op.f("payment_recovery_sessions_proof_nonce_key")
        ),
        sa.UniqueConstraint("token", name=op.f("payment_recovery_sessions_token_key")),
    )
    op.create_index(
        op.f("ix_payment_recovery_sessions_expires_at"),
        "payment_recovery_sessions",
        ["expires_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_payment_recovery_sessions_payment_method_id"),
        "payment_recovery_sessions",
        ["payment_method_id"],
        unique=False,
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_table("payment_recovery_sessions")
