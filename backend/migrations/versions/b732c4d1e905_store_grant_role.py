"""Add the staff role to each shop grant."""

import sqlalchemy as sa
from alembic import op

revision = "b732c4d1e905"
down_revision = "a3e8c6b1d407"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("xy_account_grants", sa.Column("store_role", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("xy_account_grants", "store_role")
