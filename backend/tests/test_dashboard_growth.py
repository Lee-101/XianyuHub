from datetime import UTC, datetime, timedelta

from app.core.db import session_factory
from app.core.security import hash_password
from app.domains.account.models import AccountGrant, XyAccount
from app.domains.message.models import ChatMessage, Conversation, MessageSource
from app.domains.order.models import Order, OrderState
from app.domains.system import dashboard
from app.domains.system.dashboard_growth import BEIJING, growth_windows
from app.domains.system.models import Role, User


def test_growth_windows_follow_beijing_calendar_and_match_elapsed_time():
    current, previous, elapsed = growth_windows("day", datetime(2026, 11, 26, 17, 30, tzinfo=UTC))
    assert current == datetime(2026, 11, 27, tzinfo=BEIJING)
    assert previous == datetime(2026, 11, 26, tzinfo=BEIJING)
    assert elapsed == timedelta(hours=1, minutes=30)

    current, previous, elapsed = growth_windows("week", datetime(2026, 11, 27, 3, tzinfo=UTC))
    assert current == datetime(2026, 11, 23, tzinfo=BEIJING)
    assert previous == datetime(2026, 11, 16, tzinfo=BEIJING)
    assert elapsed == timedelta(days=4, hours=11)

    current, previous, elapsed = growth_windows("month", datetime(2026, 1, 3, 10, tzinfo=UTC))
    assert current == datetime(2026, 1, 1, tzinfo=BEIJING)
    assert previous == datetime(2025, 12, 1, tzinfo=BEIJING)
    assert elapsed == timedelta(days=2, hours=18)

    current, previous, elapsed = growth_windows("month", datetime(2026, 3, 30, 10, tzinfo=UTC))
    assert current == datetime(2026, 3, 1, tzinfo=BEIJING)
    assert previous == datetime(2026, 2, 1, tzinfo=BEIJING)
    assert elapsed == timedelta(days=28)


async def test_growth_compares_sources_without_counting_late_records_or_other_accounts(admin_client, monkeypatch):
    now = datetime(2026, 11, 27, 3, 30, tzinfo=UTC)

    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz)

    monkeypatch.setattr(dashboard, "datetime", FixedTime)
    start = datetime(2026, 11, 26, 16, tzinfo=UTC)
    day = timedelta(days=1)
    async with session_factory()() as session:
        member = User(username="growth-member", password_hash=hash_password("growth-member-pass"), role=Role.MEMBER)
        session.add(member)
        await session.flush()
        own = XyAccount(owner_id=member.id, unb="growth-own", device_id="growth-own")
        other = XyAccount(owner_id=1, unb="growth-other", device_id="growth-other")
        session.add_all([own, other])
        await session.flush()
        for index, (account, timestamp, amount) in enumerate(
            [
                (own, start, 100.12),
                (own, start + timedelta(hours=9), 10.10),
                (own, start + timedelta(hours=10), None),
                (own, start - day + timedelta(hours=11, minutes=29), 50.11),
                (own, start - day + timedelta(hours=11, minutes=30), 999),
                (own, now, 999),
                (own, None, 999),
                (other, start, 999),
            ]
        ):
            session.add(
                Order(
                    account_id=account.id,
                    order_id=f"growth-{index}",
                    actual_paid_at=timestamp,
                    amount=amount,
                    status=OrderState.PAID,
                )
            )

        item_chat = Conversation(account_id=own.id, cid="item", item_id="product-1")
        general_chat = Conversation(account_id=own.id, cid="general")
        outside_chat = Conversation(account_id=other.id, cid="outside", item_id="product-1")
        session.add_all([item_chat, general_chat, outside_chat])
        await session.flush()
        for chat, hours, direction, source, is_system in [
            (item_chat, 0, "in", MessageSource.BUYER, False),
            (item_chat, 0.5, "in", MessageSource.BUYER, False),
            (item_chat, 1, "in", MessageSource.BUYER, False),
            (item_chat, 2, "out", MessageSource.WEB_MANUAL, False),
            (item_chat, 3, "in", MessageSource.BUYER, True),
            (general_chat, 4, "in", MessageSource.BUYER, False),
            (outside_chat, 5, "in", MessageSource.BUYER, False),
        ]:
            session.add(
                ChatMessage(
                    account_id=chat.account_id,
                    conversation_id=chat.id,
                    direction=direction,
                    source=source,
                    is_system=is_system,
                    created_at=start + timedelta(hours=hours),
                )
            )
        await session.commit()

    login = await admin_client.post(
        "/api/v1/auth/login", json={"username": "growth-member", "password": "growth-member-pass"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    response = await admin_client.get("/api/v1/dashboard/growth", params={"period": "day"}, headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["has_accounts"] and not result["clipped"]
    assert result["current"]["totals"] == {
        "paid_amount": 110.22,
        "paid_orders": 3,
        "inquiries": 1,
        "order_average": 55.11,
    }
    assert result["previous"]["totals"]["paid_amount"] == 50.11
    assert result["previous"]["totals"]["inquiries"] == 0
    points = result["points"]
    assert len(points) == 24 and points[0]["label"] == "00:00"
    assert [point["current"]["inquiries"] for point in points[:5]] == [1, 1, 0, 0, 0]
    assert points[10]["current"]["paid_orders"] == 1 and points[10]["current"]["paid_amount"] is None
    assert points[11]["previous"]["paid_orders"] == 1 and points[12]["previous"] is None

    for period, label, length in [("week", "周一", 7), ("month", "1日", 27)]:
        response = await admin_client.get("/api/v1/dashboard/growth", params={"period": period}, headers=headers)
        assert response.status_code == 200, response.text
        points = response.json()["points"]
        assert len(points) == length and points[0]["label"] == label

    response = await admin_client.get("/api/v1/dashboard/growth", params={"period": "day"})
    assert response.json()["current"]["totals"]["paid_orders"] == 4
    assert response.json()["current"]["totals"]["inquiries"] == 2

    account_query = {"period": "day", "account_id": own.id}
    own_response = await admin_client.get("/api/v1/dashboard/growth", params=account_query, headers=headers)
    assert own_response.json() == result
    account_query["account_id"] = other.id
    denied = await admin_client.get("/api/v1/dashboard/growth", params=account_query, headers=headers)
    assert denied.status_code == 404

    async with session_factory()() as session:
        session.add(AccountGrant(user_id=member.id, account_id=other.id))
        await session.commit()
    granted = await admin_client.get("/api/v1/dashboard/growth", params=account_query, headers=headers)
    assert granted.status_code == 200
    assert granted.json()["current"]["totals"] == {
        "paid_amount": 999,
        "paid_orders": 1,
        "inquiries": 1,
        "order_average": 999,
    }
    all_granted = await admin_client.get("/api/v1/dashboard/growth", params={"period": "day"}, headers=headers)
    assert all_granted.json() == response.json()
