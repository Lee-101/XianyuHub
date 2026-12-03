import asyncio
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
import respx
from fastapi import WebSocket
from sqlalchemy import select

from app.core.db import session_factory
from app.core.realtime import RealtimeHub
from app.domains.goods import service as goods_service
from app.domains.goods.models import ItemStatus, MyItem
from app.domains.message import service as message_service
from app.domains.message.models import Conversation, ReplySuggestion
from app.domains.order import service as order_service
from app.domains.order.models import Order, OrderState
from app.intelligence.bargain import BargainPolicy, BargainState, decide, extract_buyer_offer
from app.intelligence.llm import LLMGateway, set_llm
from tests.test_messages import PriceEchoLLM, chat, im, receive  # noqa: F401
from tests.test_orders import mock_trade


def test_bargain_skips_listing_quote_parses_delta_and_avoids_float_drift():
    assert extract_buyer_offer("你标价1000，能便宜点吗", 1000) is None
    assert extract_buyer_offer("页面写着1000，太贵了", 1000) is None
    assert extract_buyer_offer("少100行不行", 1000) == 900
    assert extract_buyer_offer("便宜200块出吗", 1000) == 800
    assert extract_buyer_offer("能减50吗", 1000) == 950
    assert extract_buyer_offer("便宜点，850出吗", 1000) == 850

    # 浮点精度与标价上限护栏
    p = BargainPolicy(list_price=10.0, floor_price=8.0, round_to=0.1)
    d = decide(p, BargainState(), "能便宜点吗")
    assert d.offer == 9.2 and repr(d.offer) == "9.2"

    # 上次报价高于当前标价（中途降价）或底价接近标价时，报价不得高于标价
    p2 = BargainPolicy(list_price=100.5, floor_price=100.2, round_to=1.0)
    d2 = decide(p2, BargainState(rounds=1, last_offer=150.0), "能便宜点吗")
    assert p2.floor_price <= d2.offer <= p2.list_price


async def test_suggestion_is_idempotent_and_advances_bargain_state(admin_client, im):  # noqa: F811
    account_id, fake = im
    set_llm(LLMGateway(provider=PriceEchoLLM()))
    await admin_client.patch(f"/api/v1/accounts/{account_id}", json={"settings": {"ai_mode": "suggest"}})

    # 第 1 轮议价建议
    await receive(account_id, chat("能便宜点吗"))
    convs = (await admin_client.get("/api/v1/messages/conversations")).json()
    conv_id = convs[0]["id"]
    sugs1 = (await admin_client.get(f"/api/v1/messages/conversations/{conv_id}/suggestions")).json()
    assert len(sugs1) == 1 and "920" in sugs1[0]["note"]
    sug_id = sugs1[0]["id"]

    # 第一次发送成功，第二次重复发送返回 409 且不重发
    r1 = await admin_client.post(f"/api/v1/messages/suggestions/{sug_id}/send")
    assert r1.status_code == 200 and r1.json()["status"] == "sent"
    r2 = await admin_client.post(f"/api/v1/messages/suggestions/{sug_id}/send")
    assert r2.status_code == 409
    r3 = await admin_client.post(f"/api/v1/messages/suggestions/{sug_id}/discard")
    assert r3.status_code == 409
    assert len(fake.sent) == 1

    async with session_factory()() as s:
        conv = await s.get(Conversation, conv_id)
        assert conv.bargain_rounds == 1 and conv.bargain_last_offer == 920

    # 第 2 轮议价应沿梯度下探到 860，而不是停留在 920
    await receive(account_id, chat("再少点850行不行"))
    sugs2 = (await admin_client.get(f"/api/v1/messages/conversations/{conv_id}/suggestions")).json()
    assert len(sugs2) == 1 and "860" in sugs2[0]["note"]

    # 发送失败时回滚为 pending，恢复后可重试
    original_send = fake.send_text

    async def fail_once(*args, **kwargs):
        raise ConnectionError("IM 临时断线")

    fake.send_text = fail_once
    r_fail = await admin_client.post(f"/api/v1/messages/suggestions/{sugs2[0]['id']}/send")
    assert r_fail.status_code == 409
    async with session_factory()() as s:
        sug = await s.get(ReplySuggestion, sugs2[0]["id"])
        assert sug.status == "pending"

    fake.send_text = original_send
    r_retry = await admin_client.post(f"/api/v1/messages/suggestions/{sugs2[0]['id']}/send")
    assert r_retry.status_code == 200 and r_retry.json()["status"] == "sent"


@respx.mock
async def test_periodic_order_sync_runs_without_auto_delivery(admin_client, im):  # noqa: F811
    account_id, fake = im
    await admin_client.patch(f"/api/v1/accounts/{account_id}", json={"settings": {"auto_delivery": False}})
    mock_trade()
    respx.post(url__regex=r".*merchant\.sold\.get.*").mock(
        return_value=httpx.Response(
            200,
            json={
                "ret": ["SUCCESS"],
                "data": {
                    "module": {
                        "items": [
                            {
                                "commonData": {
                                    "orderId": "4400999",
                                    "orderStatus": "等待卖家发货",
                                    "itemId": "900",
                                },
                                "itemVO": {"title": "教程"},
                                "buyerInfoVO": {"buyerId": "buyer1", "userNick": "买家"},
                                "priceVO": {"totalPrice": "19.9", "buyNum": 1},
                            }
                        ],
                        "nextPage": "false",
                    }
                },
            },
        )
    )
    await order_service.sync_all_active_orders()
    async with session_factory()() as s:
        order = (await s.execute(select(Order).where(Order.order_id == "4400999"))).scalar_one_or_none()
        assert order is not None and order.status == OrderState.PAID
    assert fake.sent == []  # 未开启自动发货，只同步不发货


@respx.mock
async def test_refresh_listing_stats_preserves_stale_browse_timestamp(admin_client, im):  # noqa: F811
    account_id, _ = im
    old_ts = datetime.now(UTC) - timedelta(days=3)
    async with session_factory()() as s:
        s.add(
            MyItem(
                account_id=account_id,
                item_id="item-stale",
                title="旧统计商品",
                price=100,
                status=ItemStatus.ON_SALE,
                browse_cnt=50,
                want_cnt=2,
                stats_at=old_ts,
            )
        )
        await s.commit()

    # 详情接口未返回 browseCnt，只返回 wantCnt
    respx.post(url__regex=r".*idle\.pc\.detail.*").mock(
        return_value=httpx.Response(
            200,
            json={
                "ret": ["SUCCESS"],
                "data": {
                    "itemDO": {
                        "itemId": "item-stale",
                        "title": "旧统计商品",
                        "soldPrice": "100",
                        "wantCnt": 5,
                    },
                    "sellerDO": {"nick": "卖家"},
                },
            },
        )
    )
    await goods_service.refresh_listing_stats(account_id, limit=5)
    async with session_factory()() as s:
        item = (await s.execute(select(MyItem).where(MyItem.item_id == "item-stale"))).scalar_one()
        assert item.want_cnt == 5
        assert item.browse_cnt == 50
        saved_ts = item.stats_at.replace(tzinfo=UTC) if item.stats_at.tzinfo is None else item.stats_at
        assert abs((saved_ts - old_ts).total_seconds()) < 2


async def test_realtime_publish_does_not_block_on_slow_websocket(admin_client):
    admin_id = (await admin_client.get("/api/v1/auth/me")).json()["id"]
    hub = RealtimeHub()
    hub.send_timeout = 0.08

    slow_ws = AsyncMock(spec=WebSocket)

    async def hang(_payload: str) -> None:
        await asyncio.sleep(5)

    slow_ws.send_text.side_effect = hang
    fast_ws = AsyncMock(spec=WebSocket)

    await hub.add(slow_ws, admin_id)
    await hub.add(fast_ws, admin_id)

    t0 = time.monotonic()
    await hub.publish("message", {"text": "hi"}, remote=True)
    elapsed = time.monotonic() - t0

    fast_ws.send_text.assert_awaited_once()
    assert elapsed < 0.5
    assert hub.size == 1  # 卡死的连接已被移除


async def test_validation_hygiene_password_regex_cron_and_upload_traversal(admin_client):
    # 1. 密码超过 72 字节返回 422 而不是 bcrypt 500
    r = await admin_client.post("/api/v1/users", json={"username": "longpw", "password": "A" * 73})
    assert r.status_code == 422
    r_cn = await admin_client.post("/api/v1/users", json={"username": "longcn", "password": "密" * 25})
    assert r_cn.status_code == 422
    r_chg = await admin_client.post(
        "/api/v1/auth/password", json={"old_password": "password", "new_password": "B" * 80}
    )
    assert r_chg.status_code == 422

    # 2. ReDoS 正则拦截 + 合法正则放行
    for bad_regex in ["(a+)+$", "(a|aa)+$", "([a-z]+){2,}", "a" * 201, "(a+)\\1+"]:
        r_bad = await admin_client.post(
            "/api/v1/messages/rules",
            json={"name": "bad", "keywords": [bad_regex], "match": "regex", "reply": "hi"},
        )
        assert r_bad.status_code == 422, bad_regex
    r_ok = await admin_client.post(
        "/api/v1/messages/rules",
        json={"name": "good", "keywords": ["(包邮|顺丰)"], "match": "regex", "reply": "包邮发顺丰"},
    )
    assert r_ok.status_code == 201
    assert message_service.is_unsafe_regex("(a+)+$") is not None

    # 3. 高频 cron 绕过拦截 + 合法 5 分钟间隔放行
    for bad_cron in ["0-59 * * * *", "0,1 8 * * *", "*/1 * * * *", "* * * * * *"]:
        r_cron = await admin_client.post(
            "/api/v1/buyer/tasks", json={"name": "fast", "keywords": ["相机"], "cron": bad_cron}
        )
        assert r_cron.status_code == 422, bad_cron
    r_good_cron = await admin_client.post(
        "/api/v1/buyer/tasks", json={"name": "ok", "keywords": ["相机"], "cron": "*/5 * * * *"}
    )
    assert r_good_cron.status_code == 201

    # 4. 本地图片读取严格校验 UploadId，拒绝反斜杠路径穿越
    for bad_id in ["..\\..\\config.py", "..\\secret.txt", "not-a-hex-id.png", "a" * 32 + ".txt"]:
        with pytest.raises(FileNotFoundError):
            goods_service.load_upload(bad_id)
    r_trav = await admin_client.get("/api/v1/goods/uploads/..%5C..%5Csecret.txt")
    assert r_trav.status_code == 404
