"""Connect an operations candidate to its draft and own listing."""

import sqlalchemy as sa
from alembic import op

revision = "2c58a2f4b6d1"
down_revision = "d9a4b1e6c302"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("operations_candidates") as batch:
        batch.add_column(sa.Column("draft_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("listing_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_operations_candidates_draft_id_publish_drafts", "publish_drafts", ["draft_id"], ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_operations_candidates_listing_id_my_items", "my_items", ["listing_id"], ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_operations_candidates_draft_id", ["draft_id"])


def downgrade() -> None:
    with op.batch_alter_table("operations_candidates") as batch:
        batch.drop_index("ix_operations_candidates_draft_id")
        batch.drop_constraint("fk_operations_candidates_listing_id_my_items", type_="foreignkey")
        batch.drop_constraint("fk_operations_candidates_draft_id_publish_drafts", type_="foreignkey")
        batch.drop_column("listing_id")
        batch.drop_column("draft_id")
