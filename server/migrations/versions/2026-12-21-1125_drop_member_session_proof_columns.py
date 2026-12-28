"""drop member session proof columns

Revision ID: dfa67d415f49
Revises: 9fa2ab974834
Create Date: 2026-12-21 11:25:08.550388

"""

import sqlalchemy as sa
from alembic import op

revision = "dfa67d415f49"
down_revision = "9fa2ab974834"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None

INDEX = "ix_member_sessions_proof_nonce"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_index(INDEX, table_name="member_sessions")
    op.drop_column("member_sessions", "proof_expires_at")
    op.drop_column("member_sessions", "proof_nonce")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "member_sessions",
        sa.Column("proof_nonce", sa.String(), nullable=True),
        if_not_exists=True,
    )
    op.add_column(
        "member_sessions",
        sa.Column("proof_expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
        if_not_exists=True,
    )

    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            op.drop_index(
                INDEX,
                table_name="member_sessions",
                postgresql_concurrently=True,
                if_exists=True,
            )
            op.create_index(
                INDEX,
                "member_sessions",
                ["proof_nonce"],
                unique=True,
                postgresql_concurrently=True,
            )
        finally:
            op.execute("RESET lock_timeout")
