"""Index the readable passages in an uploaded operations document."""

import sqlalchemy as sa
from alembic import op

revision = "a3e8c6b1d407"
down_revision = "f1b7d3e9a205"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operations_passages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "document_id", sa.Integer(), sa.ForeignKey("operations_documents.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("section", sa.String(240), nullable=False),
        sa.Column("anchor", sa.String(24), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("keywords", sa.Text(), nullable=False),
    )
    op.create_index("ix_operations_passages_document_id", "operations_passages", ["document_id"])


def downgrade() -> None:
    op.drop_table("operations_passages")
