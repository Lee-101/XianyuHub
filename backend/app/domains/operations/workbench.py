from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.core.deps import CurrentUser, SessionDep
from app.domains.account.access import staff_route
from app.domains.account.service import accessible_account_ids, get_account_for
from app.domains.goods.models import DraftStatus, MyItem, PublishDraftRecord
from app.domains.operations.models import OperationsCandidate, OperationsReview
from app.domains.operations.product_review import product_review
from app.domains.operations.recommendations import recommendation_report
from app.domains.operations.recommendations import router as sourcing_router
from app.domains.operations.weekly_report import weekly_report
from app.domains.system.dashboard_growth import BEIJING, GrowthPeriod
from app.domains.system.models import Role

router = APIRouter(prefix="/workbench")
router.include_router(sourcing_router)

Amount = Annotated[int, Field(ge=0, le=1_000_000_000)]
Count = Annotated[int, Field(ge=0, le=1_000_000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


def validate_week(week: date | None, now: datetime) -> None:
    if week is not None and (week.weekday() != 0 or not date(1970, 1, 5) <= week <= now.astimezone(BEIJING).date()):
        raise HTTPException(400, "请选择本周或更早的周一")


class CandidateIn(BaseModel):
    title: Title
    stage: Literal["candidate", "sampled", "listed", "paused"] = "candidate"
    supplier: str = Field("", max_length=240)
    price_cents: Amount | None = None
    cost_cents: Amount | None = None
    shipping_cents: Amount | None = None
    extras_cents: Amount | None = None
    next_step: str = Field("", max_length=2000)


class CandidateOut(CandidateIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int | None
    source_item_id: str | None
    draft_id: int | None = None
    draft_status: str | None = None
    listing_id: int | None = None
    listing_item_id: str | None = None
    published_item_id: str | None = None

    @computed_field
    @property
    def estimated_profit_cents(self) -> int | None:
        if (
            self.price_cents is None
            or self.cost_cents is None
            or self.shipping_cents is None
            or self.extras_cents is None
        ):
            return None
        return self.price_cents - self.cost_cents - self.shipping_cents - self.extras_cents


class CandidateCreate(CandidateIn):
    account_id: int | None = Field(default=None, gt=0)


class CandidateDraftIn(BaseModel):
    account_id: int | None = Field(default=None, gt=0)


class CandidateListingIn(BaseModel):
    listing_id: int = Field(gt=0)


class RecommendationCandidateIn(BaseModel):
    account_id: int = Field(gt=0)
    source_item_id: str = Field(min_length=1, max_length=32)


class ReviewIn(BaseModel):
    paid_orders: Count | None = None
    refunds: Count | None = None
    settlement_cents: Amount | None = None
    expenses_cents: Amount | None = None
    findings: str = Field("", max_length=2000)
    next_step: str = Field("", max_length=2000)


class ReviewOut(ReviewIn):
    model_config = ConfigDict(from_attributes=True)

    week: date

    @computed_field
    @property
    def net_cents(self) -> int | None:
        if self.settlement_cents is None or self.expenses_cents is None:
            return None
        return self.settlement_cents - self.expenses_cents


@router.get("/product-review")
@staff_route("operations")
async def get_product_review(
    user: CurrentUser,
    session: SessionDep,
    period: GrowthPeriod = "week",
    account_id: int | None = None,
    product_id: int | None = None,
    week: date | None = None,
) -> dict:
    now = datetime.now(UTC)
    if period == "week":
        validate_week(week, now)
    else:
        week = None
    if account_id is not None:
        ids = [(await get_account_for(session, user, account_id)).id]
    else:
        ids = await accessible_account_ids(session, user)
    if product_id is not None:
        selected = select(MyItem.id).where(MyItem.id == product_id)
        if ids is not None:
            selected = selected.where(MyItem.account_id.in_(ids))
        if await session.scalar(selected) is None:
            raise HTTPException(404, "商品不存在")
    return await product_review(session, ids, period, now, product_id, week_start=week)


@router.get("/candidates", response_model=list[CandidateOut])
@staff_route("operations")
async def list_candidates(
    user: CurrentUser, session: SessionDep, account_id: int | None = None
) -> list[CandidateOut]:
    from_draft = aliased(MyItem)
    stmt = (
        select(OperationsCandidate, PublishDraftRecord, MyItem, from_draft)
        .outerjoin(PublishDraftRecord, and_(
            PublishDraftRecord.id == OperationsCandidate.draft_id,
            PublishDraftRecord.account_id == OperationsCandidate.account_id,
        ))
        .outerjoin(MyItem, and_(
            MyItem.id == OperationsCandidate.listing_id, MyItem.account_id == OperationsCandidate.account_id,
        ))
        .outerjoin(from_draft, and_(
            from_draft.account_id == PublishDraftRecord.account_id,
            from_draft.item_id == PublishDraftRecord.item_id,
            PublishDraftRecord.status == DraftStatus.PUBLISHED,
        ))
        .order_by(OperationsCandidate.id.desc())
    )
    if account_id is not None:
        await get_account_for(session, user, account_id)
        stmt = stmt.where(OperationsCandidate.account_id == account_id)
    else:
        ids = await accessible_account_ids(session, user)
        if ids is not None:
            scoped = OperationsCandidate.account_id.in_(ids)
            stmt = stmt.where(
                scoped if user.role == Role.STAFF else or_(scoped, OperationsCandidate.account_id.is_(None))
            )
    output = []
    for candidate, draft, linked, published in await session.execute(stmt):
        item = linked or published
        row = CandidateOut.model_validate(candidate)
        row.draft_id = draft.id if draft else None
        row.draft_status = draft.status if draft else None
        row.listing_id = item.id if item else None
        row.listing_item_id = item.item_id if item else None
        row.published_item_id = draft.item_id if draft and draft.status == DraftStatus.PUBLISHED else None
        output.append(row)
    return output


@router.post("/candidates", response_model=CandidateOut, status_code=201)
@staff_route("operations")
async def create_candidate(body: CandidateCreate, user: CurrentUser, session: SessionDep) -> OperationsCandidate:
    if body.account_id is not None:
        await get_account_for(session, user, body.account_id)
    elif user.role == Role.STAFF:
        raise HTTPException(400, "请先选择候选所属店铺")
    candidate = OperationsCandidate(**body.model_dump())
    session.add(candidate)
    await session.commit()
    return candidate


@router.post("/candidates/from-recommendation", response_model=CandidateOut, status_code=201)
@staff_route("operations")
async def add_recommendation(
    body: RecommendationCandidateIn, user: CurrentUser, session: SessionDep, response: Response
) -> OperationsCandidate:
    account = await get_account_for(session, user, body.account_id)
    lookup = select(OperationsCandidate).where(
        OperationsCandidate.account_id == body.account_id,
        OperationsCandidate.source_item_id == body.source_item_id,
    )
    existing = await session.scalar(lookup)
    if existing is not None:
        response.status_code = 200
        return existing

    report = await recommendation_report(session, account)
    item = next((item for item in report["items"] if item["item_id"] == body.source_item_id), None)
    if item is None:
        raise HTTPException(409, "这条推荐已变化，请刷新选品推荐")
    price = item["listing_price_cents"]
    checks = "、".join(item["checks"]) or "实际进货价、运费和售后条件"
    candidate = OperationsCandidate(
        account_id=body.account_id,
        source_item_id=body.source_item_id,
        title=(item["title"].strip() or body.source_item_id)[:160],
        stage="candidate",
        supplier="",
        price_cents=price,
        next_step=f"参考挂牌价 ¥{price / 100:.2f} · {item['task_name']}\n待核实 · {checks}"[:2000],
    )
    session.add(candidate)
    try:
        await session.commit()
        return candidate
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(lookup)
        if existing is None:
            raise
        response.status_code = 200
        return existing


async def own_candidate(
    candidate_id: int, user: CurrentUser, session: SessionDep, *, lock: bool = False,
) -> OperationsCandidate:
    candidate = await session.get(OperationsCandidate, candidate_id, with_for_update=lock)
    if candidate is None or (candidate.account_id is None and user.role == Role.STAFF):
        raise HTTPException(404, "商品记录不存在")
    if candidate.account_id is not None:
        ids = await accessible_account_ids(session, user)
        if ids is not None and candidate.account_id not in ids:
            raise HTTPException(404, "商品记录不存在")
    return candidate


@router.put("/candidates/{candidate_id}", response_model=CandidateOut)
@staff_route("operations")
async def update_candidate(
    candidate_id: int, body: CandidateIn, user: CurrentUser, session: SessionDep
) -> OperationsCandidate:
    candidate = await own_candidate(candidate_id, user, session)
    for key, value in body.model_dump().items():
        setattr(candidate, key, value)
    await session.commit()
    return candidate


@router.post("/candidates/{candidate_id}/draft")
async def candidate_draft(
    candidate_id: int, body: CandidateDraftIn, user: CurrentUser, session: SessionDep,
) -> dict[str, int]:
    candidate = await own_candidate(candidate_id, user, session, lock=True)
    if candidate.listing_id is not None:
        raise HTTPException(409, "该候选已关联自己的商品")
    account_id = candidate.account_id or body.account_id
    if account_id is None:
        raise HTTPException(400, "请先选择草稿所属店铺")
    if body.account_id is not None and account_id != body.account_id:
        raise HTTPException(409, "草稿店铺须与候选归属相同")
    await get_account_for(session, user, account_id)
    if candidate.draft_id is not None:
        draft = await session.get(PublishDraftRecord, candidate.draft_id)
        if draft is not None and draft.account_id == account_id:
            return {"draft_id": draft.id}
        raise HTTPException(409, "已关联草稿的店铺变化，请核对草稿状态")
    draft = PublishDraftRecord(
        account_id=account_id,
        created_by=user.id,
        title=candidate.title[:60] if candidate.source_item_id is None else "",
        price=(candidate.price_cents or 0) / 100 if candidate.source_item_id is None else 0,
        status=DraftStatus.DRAFT,
    )
    session.add(draft)
    await session.flush()
    candidate.account_id = account_id
    candidate.draft_id = draft.id
    await session.commit()
    return {"draft_id": draft.id}


@router.put("/candidates/{candidate_id}/listing", response_model=CandidateOut)
@staff_route("operations")
async def link_candidate_listing(
    candidate_id: int, body: CandidateListingIn, user: CurrentUser, session: SessionDep,
) -> CandidateOut:
    candidate = await own_candidate(candidate_id, user, session, lock=True)
    item = await session.get(MyItem, body.listing_id)
    if item is None or (candidate.account_id is not None and item.account_id != candidate.account_id):
        raise HTTPException(404, "该店铺商品不存在")
    await get_account_for(session, user, item.account_id)
    if candidate.draft_id is not None:
        raise HTTPException(409, "已有发布草稿，同步后将自动关联发布的商品")
    candidate.account_id = item.account_id
    candidate.listing_id = item.id
    if candidate.stage != "paused":
        candidate.stage = "listed"
    await session.commit()
    row = CandidateOut.model_validate(candidate)
    row.listing_item_id = item.item_id
    return row


@router.get("/reviews", response_model=list[ReviewOut])
async def list_reviews(_: CurrentUser, session: SessionDep) -> list[OperationsReview]:
    return list((await session.scalars(select(OperationsReview).order_by(OperationsReview.week.desc()))).all())


@router.get("/weekly-report")
@staff_route("operations")
async def get_weekly_report(
    user: CurrentUser, session: SessionDep, week: date | None = None, account_id: int | None = None
) -> dict:
    now = datetime.now(UTC)
    validate_week(week, now)
    if account_id is not None:
        ids = [(await get_account_for(session, user, account_id)).id]
    else:
        ids = await accessible_account_ids(session, user)
    return await weekly_report(session, ids, now, week)


@router.put("/reviews/{week}", response_model=ReviewOut)
async def save_review(week: date, body: ReviewIn, _: CurrentUser, session: SessionDep) -> OperationsReview:
    if week.weekday() != 0:
        raise HTTPException(400, "请选择复盘周的周一")
    values = body.model_dump()
    review = await session.get(OperationsReview, week)
    if review is None:
        review = OperationsReview(week=week, **values)
        session.add(review)
        try:
            await session.commit()
            return review
        except IntegrityError:
            await session.rollback()
            review = await session.get(OperationsReview, week)
            if review is None:
                raise
    for key, value in values.items():
        setattr(review, key, value)
    await session.commit()
    return review
