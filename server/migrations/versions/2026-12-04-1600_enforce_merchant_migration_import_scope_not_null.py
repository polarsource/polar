"""enforce merchant_migrations.import_scope NOT NULL

Revision ID: 9b4e1d7c2a58
Revises: 3f8d2c6a1e47
Create Date: 2026-12-04 16:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "9b4e1d7c2a58"
down_revision = "3f8d2c6a1e47"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


NOT_NULL_CHECK = "merchant_migrations_import_scope_not_null_check"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        try:
            # 3f8d2c6a1e47 added import_scope with a constant server default, so
            # existing rows read 'subscriptions' and this safety-net UPDATE matches
            # no rows.
            op.execute(
                "UPDATE merchant_migrations SET import_scope = 'subscriptions' "
                "WHERE import_scope IS NULL"
            )

            validated: bool | None = None
            if not op.get_context().as_sql:
                validated = op.get_bind().scalar(
                    sa.text(
                        "SELECT convalidated FROM pg_constraint "
                        "WHERE conname = :name "
                        "AND conrelid = 'merchant_migrations'::regclass"
                    ),
                    {"name": NOT_NULL_CHECK},
                )

            if validated is None:
                op.execute(
                    f"ALTER TABLE merchant_migrations ADD CONSTRAINT {NOT_NULL_CHECK} "
                    "CHECK (import_scope IS NOT NULL) NOT VALID"
                )
            if not validated:
                op.execute(
                    f"ALTER TABLE merchant_migrations VALIDATE CONSTRAINT {NOT_NULL_CHECK}"
                )

            op.alter_column(
                "merchant_migrations",
                "import_scope",
                existing_type=sa.String(length=32),
                existing_server_default=sa.text("'subscriptions'::character varying"),
                nullable=False,
            )
            op.execute(
                f"ALTER TABLE merchant_migrations DROP CONSTRAINT {NOT_NULL_CHECK}"
            )
        finally:
            op.execute("RESET lock_timeout")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        try:
            op.alter_column(
                "merchant_migrations",
                "import_scope",
                existing_type=sa.String(length=32),
                existing_server_default=sa.text("'subscriptions'::character varying"),
                nullable=True,
            )
        finally:
            op.execute("RESET lock_timeout")
