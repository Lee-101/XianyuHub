import json
from unittest.mock import AsyncMock

from fastapi import WebSocket

from app.core.db import session_factory
from app.core.realtime import RealtimeHub
from app.domains.account.models import XyAccount
from app.domains.system.models import Role, User


async def test_realtime_checks_current_store_grant_on_existing_connections(admin_client):
    admin_id = (await admin_client.get("/api/v1/auth/me")).json()["id"]
    async with session_factory()() as session:
        member = User(username="realtime-staff", password_hash="unused", role=Role.MEMBER)
        disabled = User(username="realtime-disabled", password_hash="unused", role=Role.MEMBER, is_active=False)
        account = XyAccount(owner_id=admin_id, unb="realtime-shop", device_id="realtime-shop")
        session.add_all([member, disabled, account])
        await session.commit()

    hub = RealtimeHub()
    admin_socket, member_socket, disabled_socket = [AsyncMock(spec=WebSocket) for _ in range(3)]
    await hub.add(admin_socket, admin_id)
    await hub.add(member_socket, member.id)
    await hub.add(disabled_socket, disabled.id)

    grants = f"/api/v1/accounts/{account.id}/grants"
    assert (await admin_client.post(grants, json={"user_id": member.id})).status_code == 201
    assert (await admin_client.post(grants, json={"user_id": disabled.id})).status_code == 201
    await hub.publish("message", {"text": "first"}, account_id=account.id, remote=True)
    member_socket.send_text.assert_awaited_once()
    assert json.loads(member_socket.send_text.await_args.args[0])["data"]["text"] == "first"
    disabled_socket.send_text.assert_not_awaited()

    assert (await admin_client.delete(f"{grants}/{member.id}")).status_code == 204
    await hub.publish("message", {"text": "second"}, account_id=account.id, remote=True)
    member_socket.send_text.assert_awaited_once()
    disabled_socket.send_text.assert_not_awaited()
    assert admin_socket.send_text.await_count == 2
