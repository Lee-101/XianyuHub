"""Store shared product follow-up and weekly operations reviews."""

import sqlalchemy as sa
from alembic import op

revision = "f1b7d3e9a205"
down_revision = "e2a6d1c8f304"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operations_candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("supplier", sa.String(240), nullable=False),
        sa.Column("price_cents", sa.Integer(), nullable=True),
        sa.Column("cost_cents", sa.Integer(), nullable=True),
        sa.Column("shipping_cents", sa.Integer(), nullable=True),
        sa.Column("extras_cents", sa.Integer(), nullable=True),
        sa.Column("next_step", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "operations_reviews",
        sa.Column("week", sa.Date(), primary_key=True),
        sa.Column("paid_orders", sa.Integer(), nullable=True),
        sa.Column("refunds", sa.Integer(), nullable=True),
        sa.Column("settlement_cents", sa.Integer(), nullable=True),
        sa.Column("expenses_cents", sa.Integer(), nullable=True),
        sa.Column("findings", sa.Text(), nullable=False),
        sa.Column("next_step", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("operations_reviews")
    op.drop_table("operations_candidates")
