"""Period comparisons built from recorded payments and product conversations."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Literal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.account.models import XyAccount
from app.domains.message.models import ChatMessage, Conversation, MessageSource
from app.domains.order.models import Order

GrowthPeriod = Literal["day", "week", "month"]
BEIJING = timezone(timedelta(hours=8))
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


def product_inquiry():
    return (
        (ChatMessage.direction == "in")
        & (ChatMessage.source == MessageSource.BUYER)
        & ChatMessage.is_system.is_(False)
        & Conversation.item_id.is_not(None)
        & (Conversation.item_id != "")
    )


def growth_windows(
    period: GrowthPeriod, now: datetime, *, week_start: date | None = None
) -> tuple[datetime, datetime, timedelta]:
    local_now = now.astimezone(BEIJING)
    if period == "week" and week_start is not None:
        current = datetime.combine(week_start, time.min, tzinfo=BEIJING)
        return current, current - 7 * DAY, min(local_now - current, 7 * DAY)
    current = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "month":
        current = current.replace(day=1)
        previous = (current - DAY).replace(day=1)
    else:
        if period == "week":
            current -= current.weekday() * DAY
        previous = current - (7 * DAY if period == "week" else DAY)
    # Limit both windows to the same elapsed time when the previous month was shorter.
    return current, previous, min(local_now - current, current - previous)


@dataclass
class Totals:
    orders: int = 0
    amount: Decimal = Decimal(0)
    orders_with_amount: int = 0
    conversations: set[int] = field(default_factory=set)

    def add_payment(self, amount: float | None) -> None:
        self.orders += 1
        if amount is not None:
            self.amount += Decimal(str(amount))
            self.orders_with_amount += 1

    def values(self) -> dict[str, int | float | None]:
        return {
            "paid_amount": float(round(self.amount, 2)) if self.orders_with_amount or not self.orders else None,
            "paid_orders": self.orders,
            "inquiries": len(self.conversations),
            "order_average": (
                float(round(self.amount / self.orders_with_amount, 2)) if self.orders_with_amount else None
            ),
        }


async def dashboard_growth(
    session: AsyncSession,
    account_ids: list[int] | None,
    period: GrowthPeriod,
    now: datetime,
    *,
    week_start: date | None = None,
) -> dict:
    current, previous, elapsed = growth_windows(period, now, week_start=week_start)
    interval = HOUR if period == "day" else DAY
    bucket_count, remainder = divmod(elapsed, interval)
    bucket_count += bool(remainder)
    current_start, previous_start = current.astimezone(UTC), previous.astimezone(UTC)
    current_end, previous_end = current_start + elapsed, previous_start + elapsed

    def in_windows(column):
        return or_(
            (column >= current_start) & (column < current_end),
            (column >= previous_start) & (column < previous_end),
        )

    totals = {key: Totals() for key in ("current", "previous")}
    buckets = {key: [Totals() for _ in range(bucket_count)] for key in totals}

    def targets(timestamp: datetime) -> tuple[Totals, Totals]:
        utc_time = timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=UTC)
        key, start = ("current", current_start) if utc_time >= current_start else ("previous", previous_start)
        return totals[key], buckets[key][(utc_time - start) // interval]

    payments = select(Order.actual_paid_at, Order.amount).where(in_windows(Order.actual_paid_at))
    inquiries = (
        select(ChatMessage.created_at, Conversation.id)
        .join(
            Conversation,
            (ChatMessage.conversation_id == Conversation.id) & (ChatMessage.account_id == Conversation.account_id),
        )
        .where(product_inquiry(), in_windows(ChatMessage.created_at))
    )
    if account_ids is not None:
        payments = payments.where(Order.account_id.in_(account_ids))
        inquiries = inquiries.where(Conversation.account_id.in_(account_ids))
    if account_ids is None or account_ids:
        async for paid_at, amount in await session.stream(payments):
            for target in targets(paid_at):
                target.add_payment(amount)
        async for received_at, conversation_id in await session.stream(inquiries):
            for target in targets(received_at):
                target.conversations.add(conversation_id)

    labels = {
        "day": [f"{hour:02d}:00" for hour in range(24)],
        "week": [f"周{day}" for day in "一二三四五六日"],
        "month": [f"{day}日" for day in range(1, bucket_count + 1)],
    }
    has_accounts = (
        bool(account_ids) if account_ids is not None else bool(await session.scalar(select(XyAccount.id).limit(1)))
    )
    return {
        "has_accounts": has_accounts,
        "current": {"start": current, "end": current + elapsed, "totals": totals["current"].values()},
        "previous": {"start": previous, "end": previous + elapsed, "totals": totals["previous"].values()},
        "clipped": period == "month" and current + elapsed < now,
        "points": [
            {
                "label": label,
                **{key: series[index].values() if index < bucket_count else None for key, series in buckets.items()},
            }
            for index, label in enumerate(labels[period])
        ],
    }
