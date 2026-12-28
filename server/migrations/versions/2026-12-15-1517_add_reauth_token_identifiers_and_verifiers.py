"""add reauth token identifiers and verifiers

Revision ID: 679d859945fc
Revises: 5481f4fcb453
Create Date: 2026-12-15 15:17:28.429997

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "679d859945fc"
down_revision = "5481f4fcb453"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


TOKEN_TABLES = {
    "authentication_sessions": "token_hash",
    "backoffice_authentication_sessions": "token_hash",
    "customer_session_authentication_sessions": "token_hash",
    "oauth2_states": "state_hash",
}
OTP_TABLES = ("email_otps", "customer_session_email_otps")


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table, legacy_hash in TOKEN_TABLES.items():
        for column in ("token_identifier", "token_verifier"):
            op.add_column(table, sa.Column(column, sa.Text()), if_not_exists=True)
        op.alter_column(table, legacy_hash, nullable=True)
    for table in OTP_TABLES:
        op.add_column(table, sa.Column("code_verifier", sa.Text()), if_not_exists=True)
        op.alter_column(table, "code_hash", nullable=True)

    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            for table in TOKEN_TABLES:
                name = f"ix_{table}_token_identifier"
                op.drop_index(
                    name, table_name=table, postgresql_concurrently=True, if_exists=True
                )
                op.create_index(
                    name,
                    table,
                    ["token_identifier"],
                    unique=True,
                    postgresql_concurrently=True,
                )
            for table in OTP_TABLES:
                name = f"ix_{table}_session_with_verifier"
                op.drop_index(
                    name, table_name=table, postgresql_concurrently=True, if_exists=True
                )
                op.create_index(
                    name,
                    table,
                    ["authentication_session_id"],
                    unique=True,
                    postgresql_where=sa.text("code_verifier IS NOT NULL"),
                    postgresql_concurrently=True,
                )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table in OTP_TABLES:
        op.execute(f"DELETE FROM {table} WHERE code_hash IS NULL")
        op.alter_column(table, "code_hash", nullable=False)
        op.drop_column(table, "code_verifier")
    for table, legacy_hash in TOKEN_TABLES.items():
        op.execute(f"DELETE FROM {table} WHERE {legacy_hash} IS NULL")
        op.alter_column(table, legacy_hash, nullable=False)
        op.drop_column(table, "token_verifier")
        op.drop_column(table, "token_identifier")
