"""Add merchant_migrations.import_scope

Revision ID: 3f8d2c6a1e47
Revises: 5c7e2f1a9b3d
Create Date: 2026-12-04 12:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# Polar Custom Imports

# revision identifiers, used by Alembic.
revision = "3f8d2c6a1e47"
down_revision = "5c7e2f1a9b3d"
branch_labels: tuple[str] | None = None
depends_on: tuple[str] | None = None


def upgrade() -> None:
    # Ensures we don't break app by applying a deadlock-inducing migration.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column(
        "merchant_migrations",
        sa.Column(
            "import_scope",
            sa.String(length=32),
            nullable=True,
            server_default="subscriptions",
        ),
    )


def downgrade() -> None:
    op.drop_column("merchant_migrations", "import_scope")
