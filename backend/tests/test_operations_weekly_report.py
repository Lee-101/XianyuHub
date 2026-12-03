from datetime import UTC, datetime, timedelta

from app.core.db import session_factory
from app.core.security import hash_password
from app.domains.account.models import XyAccount
from app.domains.goods.models import MyItem
from app.domains.message.models import ChatMessage, Conversation, MessageSource
from app.domains.operations import workbench
from app.domains.order.models import Order, OrderState
from app.domains.system.models import Role, User


async def test_weekly_report_covers_matching_weeks_evidence_and_product_drilldown(admin_client, monkeypatch):
    now = datetime(2026, 11, 27, 7, 30, tzinfo=UTC)

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(workbench, "datetime", FrozenDateTime)
    monday = datetime(2026, 11, 22, 16, tzinfo=UTC)
    async with session_factory()() as session:
        member = User(username="weekly-operator", password_hash=hash_password("example-password"), role=Role.MEMBER)
        session.add(member)
        await session.flush()
        account = XyAccount(owner_id=member.id, unb="weekly-a", device_id="weekly-a")
        other = XyAccount(owner_id=1, unb="weekly-b", device_id="weekly-b")
        session.add_all([account, other])
        await session.flush()
        item = MyItem(account_id=account.id, item_id="weekly-product", title="桌面架")
        other_item = MyItem(account_id=other.id, item_id=item.item_id, title="其他店铺")
        session.add_all([item, other_item])
        await session.flush()
        for index, (owner, product, amount, day) in enumerate(
            [
                (account, item.item_id, 120, 1),
                (account, None, 50, 2),
                (account, item.item_id, 100, -6),
                (account, item.item_id, 90, -5),
                (account, item.item_id, 300, -1),
                (account, item.item_id, 500, 5),
                (other, item.item_id, 800, 1),
            ]
        ):
            session.add(
                Order(
                    account_id=owner.id,
                    item_id=product,
                    order_id=f"weekly-{index}",
                    amount=amount,
                    status=OrderState.PAID,
                    actual_paid_at=monday + timedelta(days=day),
                )
            )
        for index, (product, day) in enumerate(
            [(item.item_id, 1), (item.item_id, 2), (item.item_id, 3), (item.item_id, -6), ("no-local-listing", 2)]
        ):
            conv = Conversation(account_id=account.id, item_id=product, cid=f"weekly-{index}")
            session.add(conv)
            await session.flush()
            for hour in (0, 1):
                session.add(
                    ChatMessage(
                        conversation_id=conv.id,
                        account_id=account.id,
                        direction="in",
                        source=MessageSource.BUYER,
                        created_at=monday + timedelta(days=day, hours=hour),
                    )
                )
        await session.commit()

    login = await admin_client.post(
        "/api/v1/auth/login", json={"username": "weekly-operator", "password": "example-password"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    path = "/api/v1/operations/workbench/weekly-report"
    response = await admin_client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert not result["completed"]
    assert result["current"]["end"] == "2026-11-27T15:30:00+08:00"
    assert result["previous"]["end"] == "2026-11-20T15:30:00+08:00"
    assert result["current"]["totals"] == {"inquiries": 4, "paid_orders": 2, "paid_amount": 170, "order_average": 85}
    assert result["previous"]["totals"] == {"inquiries": 1, "paid_orders": 2, "paid_amount": 190, "order_average": 95}
    assert result["unmatched"]["current"] == {"inquiries": 1, "paid_orders": 1}
    assert result["findings"][0]["product_id"] == item.id
    assert "咨询 1 → 4" in result["findings"][0]["evidence"]
    assert result["products"][0]["delta"]["paid_amount"] == -70
    assert result["points"][5]["current"] is None

    historical = await admin_client.get(path, params={"week": "2026-11-16", "account_id": account.id}, headers=headers)
    assert historical.status_code == 200, historical.text
    history = historical.json()
    assert history["completed"]
    assert history["current"]["totals"]["paid_amount"] == 490
    assert history["points"][6]["current"]["paid_amount"] == 300
    drill = await admin_client.get(
        "/api/v1/operations/workbench/product-review",
        params={"week": "2026-11-16", "product_id": item.id},
        headers=headers,
    )
    assert drill.json()["current"]["totals"]["paid_amount"] == 490
    assert (await admin_client.get(path, params={"account_id": other.id}, headers=headers)).status_code == 404
    assert (await admin_client.get(path, params={"week": "2026-11-30"}, headers=headers)).status_code == 400
    assert (await admin_client.get(path, params={"week": "2026-11-26"}, headers=headers)).status_code == 400
