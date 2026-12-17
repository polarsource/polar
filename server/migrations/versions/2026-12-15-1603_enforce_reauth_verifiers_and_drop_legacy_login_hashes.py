"""enforce reauth verifiers and drop legacy login hashes

Revision ID: 7f6a98efb3e1
Revises: 679d859945fc
Create Date: 2026-12-15 16:03:05.390450

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "7f6a98efb3e1"
down_revision = "679d859945fc"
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
    # Pending logins cannot be rehashed. Wait for the expiry jobs to drain them.
    legacy_columns = {**TOKEN_TABLES, **dict.fromkeys(OTP_TABLES, "code_hash")}
    for table, column in legacy_columns.items():
        if op.get_bind().scalar(
            sa.text(f"SELECT EXISTS (SELECT 1 FROM {table} WHERE {column} IS NOT NULL)")
        ):
            raise RuntimeError(f"Legacy login records remain in {table}")

    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5min'")
        try:
            for table in OTP_TABLES:
                name = f"ix_{table}_unique_session"
                op.drop_index(
                    name, table_name=table, postgresql_concurrently=True, if_exists=True
                )
                op.create_index(
                    name,
                    table,
                    ["authentication_session_id"],
                    unique=True,
                    postgresql_concurrently=True,
                )
        finally:
            op.execute("RESET lock_timeout")

    op.execute("SET LOCAL lock_timeout = '5s'")
    for table in TOKEN_TABLES:
        op.alter_column(table, "token_identifier", nullable=False)
        op.alter_column(table, "token_verifier", nullable=False)
    for table in OTP_TABLES:
        op.alter_column(table, "code_verifier", nullable=False)
        op.drop_index(f"ix_{table}_session_with_verifier", table_name=table)
        op.drop_index(f"ix_{table}_authentication_session_id", table_name=table)
        op.execute(
            f"ALTER INDEX ix_{table}_unique_session RENAME TO ix_{table}_authentication_session_id"
        )

    op.drop_column("authentication_sessions", "token_hash")
    op.drop_column("backoffice_authentication_sessions", "token_hash")
    op.drop_column("customer_session_authentication_sessions", "token_hash")
    op.drop_column("oauth2_states", "state_hash")
    op.drop_column("email_otps", "code_hash")
    op.drop_column("customer_session_email_otps", "code_hash")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table, column in TOKEN_TABLES.items():
        op.add_column(table, sa.Column(column, sa.CHAR(64), nullable=True))
        op.create_unique_constraint(f"{table}_{column}_key", table, [column])
        op.alter_column(table, "token_identifier", nullable=True)
        op.alter_column(table, "token_verifier", nullable=True)
    for table in OTP_TABLES:
        op.add_column(table, sa.Column("code_hash", sa.CHAR(64), nullable=True))
        op.alter_column(table, "code_verifier", nullable=True)
        op.create_index(
            f"ix_{table}_session_with_verifier",
            table,
            ["authentication_session_id"],
            unique=True,
            postgresql_where=sa.text("code_verifier IS NOT NULL"),
        )
        name = f"ix_{table}_authentication_session_id"
        op.drop_index(name, table_name=table)
        op.create_index(name, table, ["authentication_session_id"])
    op.create_index("ix_email_otps_code_hash", "email_otps", ["code_hash"], unique=True)
