from datetime import UTC, datetime, timedelta

from app.core.db import session_factory
from app.core.security import hash_password
from app.domains.account.models import XyAccount
from app.domains.goods.models import MyItem
from app.domains.message.models import ChatMessage, Conversation, MessageSource
from app.domains.operations import workbench
from app.domains.operations.product_review import ProductMetrics, payment_breakdown
from app.domains.order.models import Order, OrderState
from app.domains.system.models import Role, User


async def test_synced_product_review_compares_periods_and_preserves_account_scope(admin_client, monkeypatch):
    now = datetime(2026, 11, 27, 3, 30, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(workbench, "datetime", FrozenDateTime)
    async with session_factory()() as session:
        member = User(username="product-operator", password_hash=hash_password("example-password"), role=Role.MEMBER)
        session.add(member)
        await session.flush()
        shop_a = XyAccount(owner_id=member.id, unb="review-a", device_id="review-a")
        shop_b = XyAccount(owner_id=1, unb="review-b", device_id="review-b")
        session.add_all([shop_a, shop_b])
        await session.flush()
        item_a = MyItem(account_id=shop_a.id, item_id="shared-listing-id", title="Listing A")
        item_b = MyItem(account_id=shop_b.id, item_id="shared-listing-id", title="Listing B")
        item_c = MyItem(account_id=shop_a.id, item_id="another-listing", title="Listing C")
        session.add_all([item_a, item_b, item_c])
        await session.flush()

        for index, (product, amount, age) in enumerate(
            [
                (item_a, 100.10, timedelta(hours=1)),
                (item_a, 49.80, timedelta(hours=2)),
                (item_a, 80, timedelta(days=1, hours=1)),
                (item_a, 999, timedelta(hours=18)),  # outside the previous matched window
                (item_b, 55, timedelta(hours=1)),
                (item_c, None, timedelta(hours=1)),
            ]
        ):
            session.add(
                Order(
                    account_id=product.account_id,
                    item_id=product.item_id,
                    order_id=f"review-{index}",
                    actual_paid_at=now - age,
                    status=OrderState.REFUNDED,
                    amount=amount,
                )
            )

        for index, product in enumerate([item_a, item_b, item_c]):
            conv = Conversation(account_id=product.account_id, item_id=product.item_id, cid=f"review-{index}")
            session.add(conv)
            await session.flush()
            for offset, source, system in [
                (1, MessageSource.BUYER, False),
                (2, MessageSource.BUYER, False),
                (3, MessageSource.BUYER, True),
                (24 + 2, MessageSource.BUYER, False),
            ]:
                session.add(
                    ChatMessage(
                        conversation_id=conv.id,
                        account_id=product.account_id,
                        direction="in",
                        source=source,
                        is_system=system,
                        created_at=now - timedelta(hours=offset),
                    )
                )
        await session.commit()

    path = "/api/v1/operations/workbench/product-review"
    response = await admin_client.get(path, params={"period": "day"})
    assert response.status_code == 200, response.text
    report = response.json()
    rows = {row["id"]: row for row in report["products"]}
    assert rows[item_a.id]["current"] == {"paid_orders": 2, "paid_amount": 149.9, "inquiries": 1}
    assert rows[item_a.id]["previous"] == {"paid_orders": 1, "paid_amount": 80, "inquiries": 1}
    assert rows[item_b.id]["current"]["paid_amount"] == 55
    assert rows[item_c.id]["current"]["paid_amount"] is None
    assert report["current"]["totals"] == {"paid_orders": 4, "paid_amount": 204.9, "inquiries": 3}

    login = await admin_client.post(
        "/api/v1/auth/login", json={"username": "product-operator", "password": "example-password"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    allowed = await admin_client.get(path, params={"period": "day", "product_id": item_a.id}, headers=headers)
    assert allowed.status_code == 200
    assert [row["id"] for row in allowed.json()["products"]] == [item_a.id]
    assert allowed.json()["diagnosis"]["code"] == "data_sync"
    assert allowed.json()["diagnosis"]["browse"] is None
    member_all = await admin_client.get(path, headers=headers)
    assert {row["id"] for row in member_all.json()["products"]} == {item_a.id, item_c.id}
    denied = await admin_client.get(path, params={"product_id": item_b.id}, headers=headers)
    assert denied.status_code == 404
    mismatch = await admin_client.get(path, params={"product_id": item_a.id, "account_id": shop_b.id})
    assert mismatch.status_code == 404

    params = {"account_id": shop_a.id, "item_id": item_a.item_id}
    for endpoint in ("/api/v1/orders", "/api/v1/messages/conversations"):
        filtered = await admin_client.get(endpoint, params=params)
        assert filtered.status_code == 200
        assert filtered.json()
        assert {(row["account_id"], row["item_id"]) for row in filtered.json()} == {(shop_a.id, item_a.item_id)}


async def test_attribution_uses_recent_shop_evidence_without_confusing_unknown_payment_with_no_sales(
    admin_client, monkeypatch,
):
    now = datetime(2026, 12, 2, 2, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(workbench, "datetime", FrozenDateTime)
    async with session_factory()() as session:
        shop = XyAccount(owner_id=1, unb="diagnosis", device_id="diagnosis")
        session.add(shop)
        await session.flush()
        item = MyItem(
            account_id=shop.id, item_id="stagnant", title="商品",
            synced_at=now - timedelta(minutes=30), stats_at=now - timedelta(minutes=30),
            browse_cnt=100, want_cnt=12, publish_time=now - timedelta(days=10),
        )
        session.add(item)
        for index in range(5):
            conversation = Conversation(account_id=shop.id, item_id=item.item_id, cid=f"diagnosis-{index}")
            session.add(conversation)
            await session.flush()
            session.add(ChatMessage(
                conversation_id=conversation.id, account_id=shop.id, direction="in",
                source=MessageSource.BUYER, created_at=now - timedelta(hours=1),
            ))
        await session.commit()

    path = "/api/v1/operations/workbench/product-review"
    params = {"period": "week", "product_id": item.id}
    result = await admin_client.get(path, params=params)
    assert result.status_code == 200, result.text
    finding = result.json()["diagnosis"]
    assert (finding["code"], finding["level"], finding["destination"]) == ("conversion", "hypothesis", "messages")
    assert "下一等长周期" in finding["verify"]
    assert (finding["browse"], finding["want"]) == (100, 12)
    assert datetime.fromisoformat(finding["stats_at"]).tzinfo is not None

    async with session_factory()() as session:
        session.add(Order(
            account_id=shop.id, item_id=item.item_id, order_id="undated",
            status=OrderState.COMPLETED, created_at=now - timedelta(hours=2),
        ))
        await session.commit()

    after = (await admin_client.get(path, params=params)).json()
    assert after["diagnosis"]["code"] == "payment_data"
    assert after["current"]["totals"]["paid_orders"] == 0


async def test_attribution_compares_only_eligible_same_shop_links(admin_client, monkeypatch):
    now = datetime(2026, 12, 2, 6, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(workbench, "datetime", FrozenDateTime)
    async with session_factory()() as session:
        shop = XyAccount(owner_id=1, unb="peer-a", device_id="peer-a")
        other = XyAccount(owner_id=1, unb="peer-b", device_id="peer-b")
        session.add_all([shop, other])
        await session.flush()

        for i, (account, latest_inquiries, published_days_ago) in enumerate([
            (shop, 1, 10),  # selected product
            (shop, 0, 10),
            (shop, 1, 10),
            (shop, 5, 10),
            (shop, 0, 3),  # not trading at the start of the prior period
            (other, 0, 10),
        ]):
            item = MyItem(
                account_id=account.id, item_id=f"peer-{i}",
                synced_at=now - timedelta(minutes=20), publish_time=now - timedelta(days=published_days_ago),
            )
            session.add(item)
            await session.flush()
            if i == 0:
                target = item
            conversations = [
                Conversation(account_id=account.id, item_id=item.item_id, cid=f"peer-{i}-{n}") for n in range(5)
            ]
            session.add_all(conversations)
            await session.flush()
            for conversations_in_window, reference in (
                (conversations, now - timedelta(days=7, hours=1)),
                (conversations[:latest_inquiries], now - timedelta(hours=1)),
            ):
                session.add_all([
                    ChatMessage(
                        conversation_id=conversation.id, account_id=account.id, direction="in",
                        source=MessageSource.BUYER, created_at=reference,
                    )
                    for conversation in conversations_in_window
                ])
        await session.commit()

    path = "/api/v1/operations/workbench/product-review"
    response = await admin_client.get(path, params={"product_id": target.id})
    assert response.status_code == 200, response.text
    details = response.json()
    assert details["current"]["totals"]["inquiries"] == 1
    assert details["diagnosis"]["code"] == "inquiries_down"
    assert details["diagnosis"]["peer_inquiries"] == {"eligible": 3, "dropped": 2}
    assert "官方账号通知" in details["diagnosis"]["action"]


def test_payment_breakdown_explains_mix_and_skips_missing_amounts():
    current = ProductMetrics(paid_orders=5, priced_orders=5, amount=250)
    previous = ProductMetrics(paid_orders=4, priced_orders=4, amount=400)
    assert payment_breakdown(current, previous) == {"total": -150, "volume": 75, "average_order": -225}
    current.priced_orders = 4
    assert payment_breakdown(current, previous) is None


def test_missing_publish_time_flags_clear_inquiry_drop():
    from app.domains.goods.models import ItemStatus
    from app.domains.operations.product_attribution import attribute_product

    now = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    item = MyItem(
        account_id=1, item_id="no-pub-1", title="No Publish Time", price=100,
        status=ItemStatus.ON_SALE, publish_time=None, synced_at=now,
    )
    diag = attribute_product(
        item,
        ProductMetrics(inquiries=5, paid_orders=1, amount=100.0, priced_orders=1),
        ProductMetrics(inquiries=50, paid_orders=15, amount=5000.0, priced_orders=15),
        {"undated": 0, "previous_undated": 0, "refunds": 0, "blocked": 0},
        now, now - timedelta(days=7), now, now - timedelta(days=14),
        latest=True, breakdown=None,
    )
    assert diag["code"] == "missing_publish_time"
    assert diag["level"] == "insufficient"
    assert "缺上架时间" in diag["title"]
