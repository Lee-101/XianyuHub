import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock

from fastapi import WebSocket

from app.core.db import session_factory
from app.core.realtime import RealtimeHub
from app.domains.account.models import XyAccount
from app.domains.goods.models import MyItem
from app.domains.message import router as message_router
from app.domains.message.models import ChatMessage, Conversation
from app.domains.order.models import Order


async def test_staff_role_is_checked_for_each_store_and_action(admin_client, monkeypatch):
    async with session_factory()() as session:
        shops = [
            XyAccount(
                owner_id=1,
                unb=f"staff-shop-{i}",
                device_id=f"staff-device-{i}",
                settings={"ai_instructions": "Private settings"},
            )
            for i in range(3)
        ]
        session.add_all(shops)
        await session.flush()
        convs = [Conversation(account_id=shop.id, cid=f"staff-chat-{i}") for i, shop in enumerate(shops)]
        session.add_all(convs)
        orders = []
        for i, shop in enumerate(shops):
            session.add(MyItem(account_id=shop.id, item_id=f"staff-item-{i}", title=f"Product {i}"))
            orders.append(Order(account_id=shop.id, order_id=f"staff-order-{i}"))
        session.add_all(orders)
        await session.commit()

    created = await admin_client.post(
        "/api/v1/users", json={"username": "scoped-staff", "password": "sample-pass", "role": "staff"}
    )
    assert created.status_code == 201, created.text
    staff_id = created.json()["id"]
    a, b, outside = [shop.id for shop in shops]

    async def assign(shop, role):
        return await admin_client.post(
            f"/api/v1/accounts/{shop}/grants", json={"user_id": staff_id, "store_role": role}
        )

    assert (await assign(a, None)).status_code == 400
    assert (await assign(a, "support")).status_code == 201
    assert (await assign(b, "operations")).status_code == 201
    admin_grants = await admin_client.get(f"/api/v1/users/{staff_id}/store-grants")
    assert {g["account_id"]: g["store_role"] for g in admin_grants.json()} == {a: "support", b: "operations"}

    login = await admin_client.post("/api/v1/auth/login", json={"username": "scoped-staff", "password": "sample-pass"})
    assert login.json()["user"]["store_roles"] == {str(a): "support", str(b): "operations"}
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    shops_response = await admin_client.get("/api/v1/accounts", headers=headers)
    assert {shop["id"] for shop in shops_response.json()} == {a, b}
    assert all(not shop["settings"]["ai_instructions"] for shop in shops_response.json())
    expected = {"messages/conversations": a, "goods/items": b, "orders": b}
    for suffix, allowed in expected.items():
        response = await admin_client.get(f"/api/v1/{suffix}", headers=headers)
        assert response.status_code == 200, response.text
        assert {row["account_id"] for row in response.json()} == {allowed}
    for shop in (a, outside):
        response = await admin_client.get(
            "/api/v1/operations/workbench/weekly-report", params={"account_id": shop}, headers=headers
        )
        assert response.status_code == 404
    assert (
        await admin_client.get("/api/v1/operations/workbench/weekly-report", params={"account_id": b}, headers=headers)
    ).status_code == 200

    chat = f"/api/v1/messages/conversations/{convs[0].id}"
    no_support = f"/api/v1/messages/conversations/{convs[1].id}"
    assert (await admin_client.get(chat, headers=headers)).json()["id"] == convs[0].id
    assert (await admin_client.get(no_support, headers=headers)).status_code == 404
    for order, expected_count in zip(orders, (0, 1, 0), strict=True):
        found = await admin_client.get("/api/v1/orders", headers=headers, params={"order_pk": order.id})
        assert found.status_code == 200
        assert len(found.json()) == expected_count
        if expected_count:
            assert found.json()[0]["id"] == order.id
    assert (await admin_client.post(f"{no_support}/read", headers=headers, params={"through_id": 1})).status_code == 404
    pending = await admin_client.get("/api/v1/messages/conversations", headers=headers, params={
        "account_id": b, "needs_reply": True,
    })
    assert pending.json() == [] and pending.headers["X-Total-Count"] == "0"
    reply = ChatMessage(
        id=123,
        conversation_id=convs[0].id,
        account_id=a,
        source="web_manual",
        direction="out",
        text="你好",
        is_system=False,
        created_at=datetime.now(UTC),
    )
    send = AsyncMock(return_value=reply)
    monkeypatch.setattr(message_router.service, "send_text", send)
    monkeypatch.setattr(message_router.service, "set_takeover", AsyncMock())
    assert (await admin_client.post(f"{chat}/send", json={"text": "你好"}, headers=headers)).status_code == 200
    denied_chat = f"/api/v1/messages/conversations/{convs[1].id}/send"
    assert (await admin_client.post(denied_chat, json={"text": "你好"}, headers=headers)).status_code == 404
    send.assert_awaited_once()
    for suffix in (
        f"accounts/{a}",
        "messages/rules",
        "operations/workbench/reviews",
        "cards/pools",
        "users",
        "dashboard",
    ):
        assert (await admin_client.get(f"/api/v1/{suffix}", headers=headers)).status_code == 403
    assert (
        await admin_client.patch(f"/api/v1/accounts/{b}", json={"enabled": True}, headers=headers)
    ).status_code == 403

    hub = RealtimeHub()
    ws = AsyncMock(spec=WebSocket)
    await hub.add(ws, staff_id)
    for event, account_id in (("message", a), ("message", b), ("order", a), ("order", b), ("message", outside)):
        await hub.publish(event, {"shop": account_id}, account_id=account_id, remote=True)
    assert [json.loads(args.args[0])["event"] for args in ws.send_text.await_args_list] == ["message", "order"]

    assert (await admin_client.delete(f"/api/v1/accounts/{a}/grants/{staff_id}")).status_code == 204
    await hub.publish("message", {}, account_id=a, remote=True)
    assert ws.send_text.await_count == 2
    assert (await admin_client.get("/api/v1/messages/conversations", headers=headers)).status_code == 403
    assert (await admin_client.get("/api/v1/auth/me", headers=headers)).json()["store_roles"] == {str(b): "operations"}
