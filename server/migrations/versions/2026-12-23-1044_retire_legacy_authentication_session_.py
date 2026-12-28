"""retire legacy authentication session fields

Revision ID: 3e051abe7b8e
Revises: dfa67d415f49
Create Date: 2026-12-21 10:10:51.241514

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "3e051abe7b8e"
down_revision = "dfa67d415f49"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


TABLES = (
    "authentication_sessions",
    "backoffice_authentication_sessions",
    "customer_session_authentication_sessions",
)


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    # Pending logins cannot be backfilled. Wait for the expiry jobs to drain them.
    for table in TABLES:
        if op.get_bind().scalar(
            sa.text(f"SELECT EXISTS (SELECT 1 FROM {table} WHERE step IS NOT NULL)")
        ):
            raise RuntimeError(f"Legacy authentication sessions remain in {table}")
        op.alter_column(table, "verified_factors", nullable=False)
        op.alter_column(table, "context", nullable=False)

    op.drop_column("authentication_sessions", "step")
    op.drop_column("authentication_sessions", "authentication_method_references")
    op.drop_column("authentication_sessions", "used_factors")
    op.drop_column("backoffice_authentication_sessions", "step")
    op.drop_column(
        "backoffice_authentication_sessions", "authentication_method_references"
    )
    op.drop_column("backoffice_authentication_sessions", "used_factors")
    op.drop_column("customer_session_authentication_sessions", "step")
    op.drop_column(
        "customer_session_authentication_sessions", "authentication_method_references"
    )
    op.drop_column("customer_session_authentication_sessions", "used_factors")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table in TABLES:
        op.add_column(table, sa.Column("step", sa.SmallInteger(), nullable=True))
        for column in ("authentication_method_references", "used_factors"):
            op.add_column(table, sa.Column(column, postgresql.JSONB, nullable=True))
        op.alter_column(table, "verified_factors", nullable=True)
        op.alter_column(table, "context", nullable=True)
