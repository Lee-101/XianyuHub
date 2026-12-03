"""Add per-provider billing configuration."""

import sqlalchemy as sa
from alembic import op

revision = "d9a4b1e6c302"
down_revision = "7b4d21e823fa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("llm_providers", sa.Column("usage_query_enc", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_providers", "usage_query_enc")
