"""Screen the next thing to check using the listing and its observed sales funnel."""

from datetime import UTC, datetime, timedelta

from app.domains.goods.models import ItemStatus

MIN_INQUIRIES = 5
MIN_LISTING_AGE = timedelta(hours=48)
MAX_SYNC_AGE = timedelta(hours=48)


def observed_time(value: datetime | None) -> datetime | None:
    # SQLite stores naïve timestamps for the UTC values used by the application.
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


def inquiry_drop(current: int, previous: int) -> bool:
    decrease = previous - current
    return previous >= MIN_INQUIRIES and decrease >= 3 and decrease * 10 >= previous * 3


def attribute_product(
    product, current, previous, order_health: dict, now: datetime, current_start: datetime,
    current_end: datetime, previous_start: datetime, *, latest: bool, breakdown: dict | None,
) -> dict:
    def finding(code, title, level, evidence, action, verify, destination="catalog"):
        return {
            "code": code, "title": title, "level": level, "evidence": evidence,
            "action": action, "verify": verify, "destination": destination,
        }

    synced = observed_time(product.synced_at)
    stats_at = observed_time(product.stats_at)
    published = observed_time(product.publish_time)
    counts = f"本期 {current.inquiries} 个咨询会话，{current.paid_orders} 笔有核实时间的付款。"
    prior = f"上期 {previous.inquiries} 个咨询会话，{previous.paid_orders} 笔有核实时间的付款。"
    if latest and (synced is None or now - synced > MAX_SYNC_AGE):
        return finding(
            "data_sync", "先核对同步", "insufficient", ["商品最近同步时间缺失或已超过 48 小时。", counts],
            "在商品管理核对上架状态和最近同步时间。",
            "同步完成后，对照官方后台核对同一商品和时段的数据。",
        )
    if latest and product.status != ItemStatus.ON_SALE:
        status = "已售出" if product.status == ItemStatus.SOLD else "非在售"
        return finding(
            "listing_status", "先核对在售状态", "observed", [f"最新同步状态为{status}。"],
            "核对这条商品链接当前是否适合继续经营，并检查实物库存和上架状态。",
            "确认在售与库存信息一致后，再用恢复销售后的完整时段建立基准。",
        )
    if order_health["undated"]:
        return finding(
            "payment_data", "有订单缺少实际付款时间", "insufficient",
            [counts, f"本期另有 {order_health['undated']} 条已付款相关订单缺少实际付款时间。"],
            "打开该商品订单核对实际付款时间。",
            "补齐时间后重新比较同一周期的付款单数和金额。", "orders",
        )
    if order_health["refunds"] >= 2 and order_health["refunds"] * 3 >= current.paid_orders:
        return finding(
            "after_sales", "先排查退款与履约", "observed",
            [counts, f"本期付款订单中有 {order_health['refunds']} 笔当前处于退款中或已退款。"],
            "逐单核对退款原因，优先修正重复出现的规格、库存或交期问题。",
            "复看下一批付款订单的履约和退款，给两批订单留出相同的售后观察时间。", "orders",
        )
    if order_health["blocked"]:
        return finding(
            "fulfillment", "先处理已付款订单的异常", "observed",
            [counts, f"本期付款订单中有 {order_health['blocked']} 笔当前需要人工或发货处理。"],
            "打开异常订单核对库存、发货和买家确认信息。",
            "下一周期检查同类异常是否再次出现。", "orders",
        )
    if published is not None and published >= current_end and not (current.inquiries or current.paid_orders):
        return finding(
            "not_in_period", "所选周期尚未覆盖已知上架时间", "insufficient", [counts],
            "选择包含已知上架日期的周期。",
            "对比两个有实际在售记录的等长时段。",
        )
    if latest and published is not None and now - published < MIN_LISTING_AGE:
        return finding(
            "new_listing", "新上架，继续积累样本", "insufficient", ["已核实的上架时间距今不足 48 小时。", counts],
            "确认首图、规格和发货承诺已填全，记录本轮数据。",
            "等样本积累后，比较等长时段的浏览、咨询和核实付款。",
        )
    comparable = published is not None and published <= previous_start
    if comparable and inquiry_drop(current.inquiries, previous.inquiries):
        return finding(
            "inquiries_down", "咨询减少，先排查商品触达与详情", "hypothesis", [counts, prior],
            "核对上架状态、首图、售价和描述是否有变。下一轮只测试一项。",
            "下一等长周期对照咨询和新增浏览，能找到相近未改的商品时，一起比较。",
        )
    if published is None and inquiry_drop(current.inquiries, previous.inquiries):
        return finding(
            "missing_publish_time", "咨询明显下降，缺上架时间，暂不能定位原因", "insufficient",
            [counts, prior, "商品缺少已核实的上架时间，无法确认两期是否在售时长一致。"],
            "先在商品管理同步详情并核对实际上架时间，再按可比周期排查触达与详情。",
            "补齐上架时间后，对照两期等长时段的咨询和核实付款。",
        )
    if (comparable and not order_health["previous_undated"] and previous.paid_orders >= 3
            and previous.paid_orders - current.paid_orders >= 2
            and current.inquiries >= max(previous.inquiries, MIN_INQUIRIES)):
        return finding(
            "conversion_down", "咨询持平或增加，付款减少", "hypothesis", [counts, prior],
            "抽查是否反复问到价格、规格或到货时间，先把一项关键信息写清。",
            "等长时段复看重复咨询和核实付款，留意是否有活动结束或规格缺货。", "messages",
        )
    if current.inquiries >= MIN_INQUIRIES and current.paid_orders == 0:
        return finding(
            "conversion", "先查咨询到付款的环节", "hypothesis", [counts],
            "抽看近期咨询，找出反复出现的报价、规格或交期问题。只修改最常见的一项。",
            "下一等长周期复看同类问题的咨询次数和核实付款，记录价格或库存是否同时变化。", "messages",
        )
    if (latest and published is not None and stats_at is not None and current_start <= published <= stats_at
            and current_end - timedelta(hours=24) <= stats_at <= current_end
            and (product.browse_cnt or 0) >= 30 and current.inquiries == 0 and current.paid_orders == 0):
        return finding(
            "browses_without_inquiries", "有浏览，先查详情有没有回答买家的问题", "hypothesis",
            [f"商品在本期上架，累计已有 {product.browse_cnt} 次浏览。", counts],
            "先补一项容易影响咨询的信息，比如尺寸对照或实拍细节。",
            "记录修改时的累计浏览，下一等长周期比较浏览增量和咨询。",
        )
    if comparable and breakdown and breakdown["total"] < 0:
        if breakdown["average_order"] < breakdown["volume"]:
            return finding(
                "average_order_down", "付款金额下降，客单价影响更大", "observed", [counts, prior],
                "逐单比较两期的实付金额，先核对低价规格、赠品和优惠的占比。",
                "找出变动最大的一项，下一轮同时看客单价、单量和扣除实际支出后的收益。", "orders",
            )
        return finding(
            "paid_amount_down", "付款金额下降，先核对订单量和实付", "observed", [counts, prior],
            "看付款单量从哪天开始变动，核对同期是否缺货、变价或有活动结束。",
            "下一等长周期同时看核实付款和客单价。", "orders",
        )
    if current.inquiries < MIN_INQUIRIES and current.paid_orders < 3:
        return finding(
            "low_samples", "目前样本少，先收集信号", "insufficient", [counts],
            "保留一条信息完整的链接，记下本轮浏览、想要和买家问题。",
            "在相近销售条件下复看等长周期，样本仍少时先延长观察。",
        )
    return finding(
        "observe", "目前没有明显的单项瓶颈", "insufficient", [counts, prior],
        "记录本轮真实咨询或订单里的一个常见问题，下轮只改一项。",
        "用相同时间长度复看目标指标，记录同期的库存、售价和推广变化。",
    )
