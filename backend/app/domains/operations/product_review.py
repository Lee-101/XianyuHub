"""Read-only comparison of synchronized listings and their business activity."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import and_, case, distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goods.models import ItemStatus, MyItem
from app.domains.message.models import ChatMessage, Conversation
from app.domains.operations.product_attribution import (
    MAX_SYNC_AGE,
    MIN_INQUIRIES,
    attribute_product,
    inquiry_drop,
    observed_time,
)
from app.domains.order.models import Order, OrderState
from app.domains.system.dashboard_growth import GrowthPeriod, growth_windows, product_inquiry


@dataclass
class ProductMetrics:
    inquiries: int = 0
    paid_orders: int = 0
    amount: float | None = None
    priced_orders: int = 0

    def values(self) -> dict:
        return {
            "inquiries": self.inquiries,
            "paid_orders": self.paid_orders,
            "paid_amount": round(self.amount, 2) if self.amount is not None else (None if self.paid_orders else 0),
        }


def payment_breakdown(current: ProductMetrics, previous: ProductMetrics) -> dict | None:
    if (min(current.paid_orders, previous.paid_orders) < 3
            or current.priced_orders != current.paid_orders or previous.priced_orders != previous.paid_orders
            or current.amount is None or previous.amount is None):
        return None
    after = round(Decimal(str(current.amount)), 2)
    before = round(Decimal(str(previous.amount)), 2)
    if after == before:
        return None
    average_price = (after / current.paid_orders + before / previous.paid_orders) / 2
    volume = round((current.paid_orders - previous.paid_orders) * average_price, 2)
    return {
        "total": float(after - before),
        "volume": float(volume),
        "average_order": float(after - before - volume),
    }


async def product_review(
    session: AsyncSession,
    account_ids: list[int] | None,
    period: GrowthPeriod,
    now: datetime,
    product_id: int | None,
    *,
    week_start: date | None = None,
) -> dict:
    current, previous, elapsed = growth_windows(period, now, week_start=week_start)
    current_start, previous_start = current.astimezone(UTC), previous.astimezone(UTC)
    current_end, previous_end = current_start + elapsed, previous_start + elapsed

    def comparison_range(column):
        return or_(
            and_(column >= current_start, column < current_end),
            and_(column >= previous_start, column < previous_end),
        )

    filters = []
    if account_ids is not None:
        filters.append(MyItem.account_id.in_(account_ids))
    if product_id is not None:
        filters.append(MyItem.id == product_id)

    products = (
        await session.execute(
            select(
                MyItem.id, MyItem.account_id, MyItem.item_id, MyItem.title, MyItem.status,
                MyItem.synced_at, MyItem.stats_at, MyItem.publish_time, MyItem.browse_cnt, MyItem.want_cnt,
            )
            .where(*filters)
            .order_by(MyItem.id.desc())
        )
    ).all()
    grouped = {p.id: (ProductMetrics(), ProductMetrics()) for p in products}
    inquiry_bucket = case((ChatMessage.created_at >= current_start, 0), else_=1)
    inquiries = (
        select(MyItem.id, inquiry_bucket, func.count(distinct(Conversation.id)))
        .select_from(MyItem)
        .join(
            Conversation, and_(Conversation.account_id == MyItem.account_id, Conversation.item_id == MyItem.item_id)
        )
        .join(
            ChatMessage,
            and_(ChatMessage.conversation_id == Conversation.id, ChatMessage.account_id == Conversation.account_id),
        )
        .where(product_inquiry(), comparison_range(ChatMessage.created_at))
        .group_by(MyItem.id, inquiry_bucket)
    )

    if grouped:
        paid_bucket = case((Order.actual_paid_at >= current_start, 0), else_=1)
        paid = (
            select(MyItem.id, paid_bucket, func.count(Order.id), func.sum(Order.amount), func.count(Order.amount))
            .select_from(MyItem)
            .join(Order, and_(Order.account_id == MyItem.account_id, Order.item_id == MyItem.item_id))
            .where(*filters, comparison_range(Order.actual_paid_at))
            .group_by(MyItem.id, paid_bucket)
        )
        for item, bucket, count, amount, priced in await session.execute(paid):
            metrics = grouped[item][bucket]
            metrics.paid_orders, metrics.amount, metrics.priced_orders = count, amount, priced
        for item, bucket, count in await session.execute(inquiries.where(*filters)):
            grouped[item][bucket].inquiries = count

    totals = [ProductMetrics(), ProductMetrics()]
    for pair in grouped.values():
        for total, metrics in zip(totals, pair, strict=True):
            total.paid_orders += metrics.paid_orders
            total.inquiries += metrics.inquiries
            if metrics.amount is not None:
                total.amount = (total.amount or 0) + metrics.amount

    diagnosis = None
    if product_id is not None and products:
        product = products[0]
        in_period = and_(Order.actual_paid_at >= current_start, Order.actual_paid_at < current_end)
        recorded_at = func.coalesce(Order.paid_at, Order.created_at)
        paid_states = (
            OrderState.PAID, OrderState.DELIVERING, OrderState.DELIVERED, OrderState.COMPLETED,
            OrderState.RISK_HOLD, OrderState.DELIVER_FAILED, OrderState.MANUAL, OrderState.REFUNDING, OrderState.REFUNDED,
        )
        without_paid_time = and_(
            Order.actual_paid_at.is_(None), or_(Order.paid_at.is_not(None), Order.status.in_(paid_states)),
        )
        undated, previous_undated, refunds, blocked = (
            await session.execute(
                select(
                    func.count().filter(
                        without_paid_time, recorded_at >= current_start, recorded_at < current_end,
                    ),
                    func.count().filter(
                        without_paid_time, recorded_at >= previous_start, recorded_at < previous_end,
                    ),
                    func.count().filter(in_period, Order.status.in_((OrderState.REFUNDING, OrderState.REFUNDED))),
                    func.count().filter(in_period, Order.status.in_((
                        OrderState.RISK_HOLD, OrderState.DELIVER_FAILED, OrderState.MANUAL,
                    ))),
                ).where(Order.account_id == product.account_id, Order.item_id == product.item_id)
            )
        ).one()
        order_health = {"undated": undated, "previous_undated": previous_undated, "refunds": refunds, "blocked": blocked}
        latest = week_start is None or current_end >= now
        metrics = grouped[product.id]
        breakdown = None if undated or previous_undated else payment_breakdown(*metrics)
        diagnosis = {
            **attribute_product(
                product, *metrics, order_health, now, current_start, current_end, previous_start, latest=latest,
                breakdown=breakdown,
            ),
            "synced_at": observed_time(product.synced_at),
            "stats_at": observed_time(product.stats_at),
            "browse": product.browse_cnt,
            "want": product.want_cnt,
            "payment_breakdown": breakdown,
            "payment_data_gap": "上期有订单缺少实际付款时间，付款变化需要进一步核对。" if previous_undated else None,
            "peer_inquiries": None,
        }
        if latest and diagnosis["code"] == "inquiries_down":
            peer_counts: dict[int, list[int]] = {}
            for item, bucket, count in await session.execute(inquiries.where(
                MyItem.account_id == product.account_id, MyItem.id != product.id, MyItem.status == ItemStatus.ON_SALE,
                MyItem.publish_time <= previous_start, MyItem.synced_at >= now - MAX_SYNC_AGE,
            )):
                peer_counts.setdefault(item, [0, 0])[bucket] = count
            sampled = [(after, before) for after, before in peer_counts.values() if before >= MIN_INQUIRIES]
            dropped = sum(inquiry_drop(after, before) for after, before in sampled)
            diagnosis["peer_inquiries"] = {"eligible": len(sampled), "dropped": dropped}
            if len(sampled) >= 3 and dropped * 3 >= len(sampled) * 2:
                diagnosis["action"] = "优先核对官方账号通知、库存、数据同步和投放是否在相近时间发生变化。"
                diagnosis["verify"] = "对齐时间线，确认共同变化是否先于咨询下降，再复看同批商品是否一起回稳。"

    return {
        "current": {"start": current, "end": current + elapsed, "totals": totals[0].values()},
        "previous": {"start": previous, "end": previous + elapsed, "totals": totals[1].values()},
        "clipped": period == "month" and current + elapsed < now,
        "diagnosis": diagnosis,
        "products": [
            {
                "id": p.id,
                "account_id": p.account_id,
                "item_id": p.item_id,
                "title": p.title,
                "status": p.status,
                "current": grouped[p.id][0].values(),
                "previous": grouped[p.id][1].values(),
            }
            for p in products
        ],
    }
