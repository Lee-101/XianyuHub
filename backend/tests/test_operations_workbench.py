from app.core.db import session_factory
from app.domains.account.models import XyAccount
from app.domains.goods.models import DraftStatus, MyItem, PublishDraftRecord
from app.domains.operations.models import OperationsCandidate

BASE = "/api/v1/operations/workbench"


async def test_candidate_profit_uses_complete_costs_and_saves_updates(admin_client):
    body = {"title": "桌面收纳", "price_cents": 3990, "cost_cents": 1500}
    created = await admin_client.post(f"{BASE}/candidates", json=body)
    assert created.status_code == 201, created.text
    assert created.json()["estimated_profit_cents"] is None
    item_id = created.json()["id"]
    updated = await admin_client.put(
        f"{BASE}/candidates/{item_id}",
        json={**body, "stage": "sampled", "shipping_cents": 500, "extras_cents": 200, "next_step": "核实交期"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["estimated_profit_cents"] == 1790
    items = (await admin_client.get(f"{BASE}/candidates")).json()
    assert len(items) == 1 and items[0]["stage"] == "sampled"


async def test_review_calculates_signed_net_and_keeps_one_record_per_week(admin_client):
    draft = {"paid_orders": 4, "refunds": 1, "settlement_cents": 9000, "findings": "核实实际费用"}
    url = f"{BASE}/reviews/2026-11-23"
    assert (await admin_client.put(f"{BASE}/reviews/2026-11-24", json=draft)).status_code == 400
    result = await admin_client.put(url, json=draft)
    assert result.status_code == 200, result.text
    assert result.json()["net_cents"] is None
    result = await admin_client.put(url, json={**draft, "expenses_cents": 11500, "next_step": "核对运费"})
    assert result.json()["net_cents"] == -2500
    assert len((await admin_client.get(f"{BASE}/reviews")).json()) == 1


async def test_candidate_draft_reuses_same_store_and_follows_the_published_listing(admin_client):
    async with session_factory()() as session:
        shop = XyAccount(owner_id=1, unb="candidate-shop", device_id="candidate-shop")
        other = XyAccount(owner_id=1, unb="other-shop", device_id="other-shop")
        session.add_all([shop, other])
        await session.flush()
        candidate = OperationsCandidate(
            account_id=shop.id, title="调研标题", source_item_id="competing-item",
            stage="candidate", supplier="", next_step="",
        )
        other_item = MyItem(account_id=other.id, item_id="our-listing", title="别的店铺商品")
        session.add_all([candidate, other_item])
        await session.commit()

    base = f"{BASE}/candidates/{candidate.id}"
    draft_path = f"{base}/draft"
    created = await admin_client.post(draft_path, json={"account_id": shop.id})
    assert created.status_code == 200, created.text
    draft_id = created.json()["draft_id"]
    retried = await admin_client.post(draft_path, json={"account_id": shop.id})
    assert retried.json() == {"draft_id": draft_id}
    assert (await admin_client.post(draft_path, json={"account_id": other.id})).status_code == 409
    assert (await admin_client.put(f"{base}/listing", json={"listing_id": other_item.id})).status_code == 404

    draft_url = f"/api/v1/goods/drafts/{draft_id}"
    draft = (await admin_client.get(draft_url)).json()
    assert draft["account_id"] == shop.id
    assert draft["title"] == "" and not draft["image_ids"]
    wrong_store = await admin_client.put(draft_url, json={
        "account_id": other.id, "title": "独立商品", "desc": "商品描述", "price": 15,
        "image_ids": ["example-image"],
    })
    assert wrong_store.status_code == 409, wrong_store.text

    async with session_factory()() as session:
        saved = await session.get(PublishDraftRecord, draft_id)
        saved.status = DraftStatus.PUBLISHED
        saved.item_id = "our-listing"
        await session.commit()

    pending = (await admin_client.get(f"{BASE}/candidates")).json()[0]
    assert pending["draft_status"] == "published"
    assert pending["listing_id"] is None
    assert pending["published_item_id"] == "our-listing"
    async with session_factory()() as session:
        listing = MyItem(account_id=shop.id, item_id="our-listing", title="我方新商品")
        session.add(listing)
        await session.commit()

    linked = (await admin_client.get(f"{BASE}/candidates")).json()[0]
    assert linked["listing_id"] == listing.id
    assert linked["listing_item_id"] == "our-listing"
    manual = await admin_client.post(f"{BASE}/candidates", json={"title": "已有商品", "account_id": shop.id})
    manual_id = manual.json()["id"]
    attached = await admin_client.put(f"{BASE}/candidates/{manual_id}/listing", json={"listing_id": listing.id})
    assert attached.status_code == 200, attached.text
    assert attached.json()["stage"] == "listed"
