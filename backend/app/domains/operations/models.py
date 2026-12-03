from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class OperationsDocument(IdMixin, TimestampMixin, Base):
    __tablename__ = "operations_documents"

    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(200))
    reading_text: Mapped[str] = mapped_column(Text)
    original: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)


class OperationsPassage(IdMixin, Base):
    __tablename__ = "operations_passages"

    document_id: Mapped[int] = mapped_column(ForeignKey("operations_documents.id", ondelete="CASCADE"), index=True)
    section: Mapped[str] = mapped_column(String(240))
    anchor: Mapped[str | None] = mapped_column(String(24))
    content: Mapped[str] = mapped_column(Text)
    keywords: Mapped[str] = mapped_column(Text)


class OperationsCandidate(IdMixin, TimestampMixin, Base):
    __tablename__ = "operations_candidates"
    __table_args__ = (UniqueConstraint("account_id", "source_item_id", name="uq_operations_candidate_account_source"),)

    account_id: Mapped[int | None] = mapped_column(ForeignKey("xy_accounts.id", ondelete="CASCADE"))
    source_item_id: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(160))
    stage: Mapped[str] = mapped_column(String(16))
    supplier: Mapped[str] = mapped_column(String(240))
    price_cents: Mapped[int | None] = mapped_column(Integer)
    cost_cents: Mapped[int | None] = mapped_column(Integer)
    shipping_cents: Mapped[int | None] = mapped_column(Integer)
    extras_cents: Mapped[int | None] = mapped_column(Integer)
    next_step: Mapped[str] = mapped_column(Text)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("publish_drafts.id", ondelete="SET NULL"), index=True)
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("my_items.id", ondelete="SET NULL"))


class OperationsReview(TimestampMixin, Base):
    __tablename__ = "operations_reviews"

    week: Mapped[date] = mapped_column(Date, primary_key=True)
    paid_orders: Mapped[int | None] = mapped_column(Integer)
    refunds: Mapped[int | None] = mapped_column(Integer)
    settlement_cents: Mapped[int | None] = mapped_column(Integer)
    expenses_cents: Mapped[int | None] = mapped_column(Integer)
    findings: Mapped[str] = mapped_column(Text)
    next_step: Mapped[str] = mapped_column(Text)
