"""Allow full upstream titles and URLs in the market item store."""

import sqlalchemy as sa
from alembic import op

revision = "7b4d21e823fa"
down_revision = "c164e8a30d52"
branch_labels = None
depends_on = None

_FIELD_LENGTHS = {"title": 256, "link": 512, "image_url": 512}


def upgrade() -> None:
    with op.batch_alter_table("market_items") as batch:
        for name, length in _FIELD_LENGTHS.items():
            batch.alter_column(name, existing_type=sa.String(length), type_=sa.Text(), existing_nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("market_items") as batch:
        for name, length in _FIELD_LENGTHS.items():
            batch.alter_column(name, existing_type=sa.Text(), type_=sa.String(length), existing_nullable=False)
