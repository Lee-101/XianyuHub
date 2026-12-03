"""Explain changes in the synchronized weekly sales and inquiry records."""

from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.operations.product_review import product_review
from app.domains.system.dashboard_growth import dashboard_growth


def product_changes(products: list[dict]) -> list[dict]:
    changes = []
    for row in products:
        current, previous = row["current"], row["previous"]
        amount, prior_amount = current["paid_amount"], previous["paid_amount"]
        delta = {
            "inquiries": current["inquiries"] - previous["inquiries"],
            "paid_orders": current["paid_orders"] - previous["paid_orders"],
            "paid_amount": round(amount - prior_amount, 2) if amount is not None and prior_amount is not None else None,
        }
        if any(delta.values()):
            changes.append({**row, "delta": delta})
    return sorted(
        changes,
        key=lambda row: (
            abs(row["delta"]["paid_orders"]),
            abs(row["delta"]["paid_amount"] or 0),
            abs(row["delta"]["inquiries"]),
        ),
        reverse=True,
    )


def findings_for(growth: dict, changes: list[dict]) -> list[dict]:
    current, previous = (growth[window]["totals"] for window in ("current", "previous"))
    findings = []
    if current["inquiries"] > previous["inquiries"] and current["paid_orders"] <= previous["paid_orders"]:
        product = max(
            (row for row in changes if row["delta"]["inquiries"] > 0 and row["delta"]["paid_orders"] <= 0),
            key=lambda row: row["delta"]["inquiries"],
            default=None,
        )
        findings.append(
            {
                "title": "咨询增加，付款没有同步增加",
                "evidence": f"咨询 {previous['inquiries']} → {current['inquiries']}，付款订单 {previous['paid_orders']} → {current['paid_orders']}。",
                "action": "先翻看新增咨询，核对是否反复问到报价、库存或交期。选一个问题补全商品页或快捷回复，再看下周变化。",
                "product_id": product["id"] if product else None,
            }
        )
    elif current["inquiries"] < previous["inquiries"] and current["paid_orders"] < previous["paid_orders"]:
        product = min(
            (row for row in changes if row["delta"]["inquiries"] < 0),
            key=lambda row: row["delta"]["inquiries"],
            default=None,
        )
        findings.append(
            {
                "title": "咨询和付款同时减少",
                "evidence": f"咨询 {previous['inquiries']} → {current['inquiries']}，付款订单 {previous['paid_orders']} → {current['paid_orders']}。",
                "action": "先核对两个时段的同步情况，再检查下滑商品是否仍在售、价格是否变动。选一件有代表性的商品测试首图或标题。",
                "product_id": product["id"] if product else None,
            }
        )
    elif (
        current["paid_orders"] > previous["paid_orders"]
        and current["paid_amount"] is not None
        and previous["paid_amount"] is not None
        and current["paid_amount"] < previous["paid_amount"]
    ):
        findings.append(
            {
                "title": "付款单数增加，付款金额减少",
                "evidence": f"付款订单 {previous['paid_orders']} → {current['paid_orders']}，付款金额 ¥{previous['paid_amount']:,.2f} → ¥{current['paid_amount']:,.2f}。",
                "action": "检查低价商品是否占了更多订单，核对高价商品的成交变化。若要调整价格，先补齐进货和物流成本。",
                "product_id": None,
            }
        )

    for direction, title, action in (
        (1, "付款增长最多的商品", "核对这件商品的库存、交期和进货价，确认可稳定履约后再考虑增加同类商品。"),
        (-1, "付款下滑最多的商品", "先核对上架状态、库存和价格，再查看会话里有哪些反复出现的问题。"),
    ):
        product = max(changes, key=lambda row: direction * row["delta"]["paid_orders"], default=None)
        if product and direction * product["delta"]["paid_orders"] > 0:
            name = product["title"] or product["item_id"]
            before, after = (product[window]["paid_orders"] for window in ("previous", "current"))
            findings.append(
                {
                    "title": title,
                    "evidence": f"{name}的付款订单 {before} → {after}。",
                    "action": action,
                    "product_id": product["id"],
                }
            )
    if not findings and changes:
        row = changes[0]
        if row["delta"]["inquiries"]:
            metric = f"咨询 {row['previous']['inquiries']} → {row['current']['inquiries']}"
        else:
            metric = f"付款金额 ¥{row['previous']['paid_amount']:,.2f} → ¥{row['current']['paid_amount']:,.2f}"
        findings.append(
            {
                "title": "先核查变化较大的商品",
                "evidence": f"{row['title'] or row['item_id']}的{metric}。",
                "action": "结合商品趋势和实际会话核对变化，再确定下一步。",
                "product_id": row["id"],
            }
        )
    return findings


async def weekly_report(session: AsyncSession, account_ids: list[int] | None, now: datetime, week: date | None) -> dict:
    growth = await dashboard_growth(session, account_ids, "week", now, week_start=week)
    review = await product_review(session, account_ids, "week", now, None, week_start=week)
    changes = product_changes(review["products"])
    coverage = {
        window: {
            key: max(0, growth[window]["totals"][key] - review[window]["totals"][key])
            for key in ("paid_orders", "inquiries")
        }
        for window in ("current", "previous")
    }
    current = growth["current"]
    return {
        "has_accounts": growth["has_accounts"],
        "completed": current["end"] - current["start"] == timedelta(days=7),
        "current": current,
        "previous": growth["previous"],
        "points": growth["points"],
        "unmatched": coverage,
        "products": changes[:8],
        "findings": findings_for(growth, changes),
    }
