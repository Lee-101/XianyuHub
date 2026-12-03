"""Add shop and radar sample ownership to candidate products."""

import sqlalchemy as sa
from alembic import op

revision = "c164e8a30d52"
down_revision = "b732c4d1e905"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("operations_candidates") as batch:
        batch.add_column(sa.Column("account_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("source_item_id", sa.String(32), nullable=True))
        batch.create_foreign_key(
            "fk_operations_candidates_account_id_xy_accounts", "xy_accounts", ["account_id"], ["id"], ondelete="CASCADE"
        )
        batch.create_unique_constraint("uq_operations_candidate_account_source", ["account_id", "source_item_id"])


def downgrade() -> None:
    with op.batch_alter_table("operations_candidates") as batch:
        batch.drop_constraint("uq_operations_candidate_account_source", type_="unique")
        batch.drop_constraint("fk_operations_candidates_account_id_xy_accounts", type_="foreignkey")
        batch.drop_column("source_item_id")
        batch.drop_column("account_id")
