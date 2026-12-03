"""Compare recent radar results with the shop's sourcing criteria."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from math import isfinite

from fastapi import APIRouter, HTTPException
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.core.deps import CurrentUser, SessionDep
from app.domains.account.access import get_account_for, staff_route
from app.domains.account.models import SourcingProfile, XyAccount
from app.domains.buyer.models import MarketItemRecord, MonitorTask, ResultStage, TaskResult, UserMark, Verdict
from app.domains.goods.models import MyItem
from app.domains.operations.models import OperationsCandidate

router = APIRouter()
SAMPLE_DAYS = 30
MAX_SAMPLE_ROWS = 600
MAX_RECOMMENDATIONS = 12


def to_cents(value: float) -> int:
    return int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


@router.get("/sourcing-profile/{account_id}", response_model=SourcingProfile)
@staff_route("operations")
async def read_profile(account_id: int, user: CurrentUser, session: SessionDep) -> SourcingProfile:
    account = await get_account_for(session, user, account_id)
    return account.get_settings().sourcing_profile or SourcingProfile()


@router.put("/sourcing-profile/{account_id}", response_model=SourcingProfile)
@staff_route("operations")
async def save_profile(
    account_id: int, profile: SourcingProfile, user: CurrentUser, session: SessionDep
) -> SourcingProfile:
    account = await get_account_for(session, user, account_id)
    if not profile.keywords:
        raise HTTPException(400, "请填写至少一个主打品类关键词")
    account.settings = {**(account.settings or {}), "sourcing_profile": profile.model_dump()}
    await session.commit()
    return profile


@router.get("/candidate-recommendations/{account_id}")
@staff_route("operations")
async def recommend_candidates(account_id: int, user: CurrentUser, session: SessionDep) -> dict:
    account = await get_account_for(session, user, account_id)
    report = await recommendation_report(session, account)
    items = report["items"]
    if items:
        saved = dict(
            (
                await session.execute(
                    select(OperationsCandidate.source_item_id, OperationsCandidate.id).where(
                        OperationsCandidate.account_id == account_id,
                        OperationsCandidate.source_item_id.in_([item["item_id"] for item in items]),
                    )
                )
            ).all()
        )
        for item in items:
            item["candidate_id"] = saved.get(item["item_id"])
    return report


async def recommendation_report(session: AsyncSession, account: XyAccount) -> dict:
    account_id = account.id
    profile = account.get_settings().sourcing_profile
    output = {"sample_days": SAMPLE_DAYS, "sample_count": 0, "matched_count": 0, "items": []}
    if profile is None or not profile.keywords:
        return {**output, "configured": False}

    now = datetime.now(UTC)
    since = now - timedelta(days=SAMPLE_DAYS)
    in_shop = exists().where(MyItem.account_id == account_id, MyItem.item_id == MarketItemRecord.item_id)
    samples = await session.execute(
        select(MarketItemRecord, TaskResult, MonitorTask.name)
        .join(TaskResult, TaskResult.item_id == MarketItemRecord.item_id)
        .join(MonitorTask, MonitorTask.id == TaskResult.task_id)
        .options(
            load_only(
                MarketItemRecord.item_id,
                MarketItemRecord.title,
                MarketItemRecord.tags,
                MarketItemRecord.price,
                MarketItemRecord.want_cnt,
                MarketItemRecord.browse_cnt,
                MarketItemRecord.last_seen_at,
            ),
            load_only(TaskResult.id, TaskResult.verdict, TaskResult.need_confirm, TaskResult.risk_tags),
        )
        .where(
            or_(
                MonitorTask.account_id == account_id,
                and_(MonitorTask.account_id.is_(None), MonitorTask.owner_id == account.owner_id),
            ),
            MarketItemRecord.last_seen_at >= since,
            TaskResult.updated_at >= since,
            TaskResult.stage == ResultStage.EVALUATED,
            TaskResult.verdict.in_([Verdict.RECOMMEND, Verdict.CONDITIONAL]),
            TaskResult.mark.not_in([UserMark.IGNORED, UserMark.BOUGHT]),
            MarketItemRecord.price.between(0.01, 1_000_000),
            ~in_shop,
        )
        .order_by(MarketItemRecord.last_seen_at.desc(), TaskResult.updated_at.desc(), TaskResult.id.desc())
        .limit(MAX_SAMPLE_ROWS)
    )
    seen = set()
    ranked = []
    groups: dict[str, list[int]] = defaultdict(list)
    keywords = sorted(profile.keywords, key=len, reverse=True)
    exclusions = [word.casefold() for word in profile.excluded_keywords]
    for listing, result, task in samples:
        if listing.item_id in seen or listing.price is None or not isfinite(listing.price):
            continue
        seen.add(listing.item_id)
        match_text = " ".join([listing.title, *(tag for tag in listing.tags or [] if isinstance(tag, str))]).casefold()
        category = next((word for word in keywords if word.casefold() in match_text), None)
        if category is None or any(word in match_text for word in exclusions):
            continue
        price = to_cents(listing.price)
        if (profile.min_price_cents is not None and price < profile.min_price_cents) or (
            profile.max_price_cents is not None and price > profile.max_price_cents
        ):
            continue
        maximum_cost = price - profile.target_profit_cents if profile.target_profit_cents is not None else None
        if maximum_cost is not None and maximum_cost < 0:
            continue
        groups[category].append(price)
        ranked.append(
            {
                "item_id": listing.item_id,
                "title": listing.title,
                "keyword": category,
                "task_name": task,
                "listing_price_cents": price,
                "want_count": listing.want_cnt,
                "browse_count": listing.browse_cnt,
                "last_seen_at": listing.last_seen_at,
                "verdict": result.verdict,
                "max_total_cost_cents": maximum_cost,
                "checks": list(dict.fromkeys([*result.need_confirm, *result.risk_tags]))[:4],
            }
        )

    ranked.sort(
        key=lambda row: (row["verdict"] == Verdict.RECOMMEND, row["want_count"] or 0, row["last_seen_at"]), reverse=True
    )
    return {
        **output,
        "configured": True,
        "sample_count": len(seen),
        "matched_count": len(ranked),
        "items": [
            {**row, "comparison_prices": {"min_cents": min(prices), "max_cents": max(prices), "count": len(prices)}}
            for row in ranked[:MAX_RECOMMENDATIONS]
            for prices in (groups[row["keyword"]],)
        ],
    }
