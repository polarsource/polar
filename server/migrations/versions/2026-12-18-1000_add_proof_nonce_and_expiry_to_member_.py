"""add proof nonce and expiry to member sessions

Revision ID: 8bb34cdde0eb
Revises: ee4cf870b81b
Create Date: 2026-12-17 15:58:27.852313

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "8bb34cdde0eb"
down_revision = "ee4cf870b81b"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


INDEX = "ix_member_sessions_proof_nonce"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "member_sessions", sa.Column("proof_nonce", sa.String(), nullable=True)
    )
    op.add_column(
        "member_sessions",
        sa.Column("proof_expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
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


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_index(INDEX, table_name="member_sessions")
    op.drop_column("member_sessions", "proof_expires_at")
    op.drop_column("member_sessions", "proof_nonce")
