import asyncio
from datetime import UTC, datetime, timedelta

from app.core.db import session_factory
from app.core.security import hash_password
from app.domains.account.models import AccountGrant, StoreRole, XyAccount
from app.domains.buyer.models import MarketItemRecord, MonitorTask, ResultStage, TaskResult, UserMark, Verdict
from app.domains.goods.models import MyItem
from app.domains.system.models import Role, User


async def test_recommendations_use_recent_scoped_radar_results_and_clear_price_basis(admin_client):
    now = datetime.now(UTC)
    async with session_factory()() as session:
        staff = User(username="sourcing-staff", role=Role.STAFF, password_hash=hash_password("example-password"))
        own = XyAccount(owner_id=1, unb="sourcing-a", device_id="sourcing-a", settings={"auto_reply": True})
        support = XyAccount(owner_id=1, unb="sourcing-b", device_id="sourcing-b")
        session.add_all([staff, own, support])
        await session.flush()
        session.add_all(
            [
                AccountGrant(user_id=staff.id, account_id=own.id, store_role=StoreRole.OPERATIONS),
                AccountGrant(user_id=staff.id, account_id=support.id, store_role=StoreRole.SUPPORT),
            ]
        )
        first = MonitorTask(owner_id=1, account_id=own.id, name="收纳任务")
        second = MonitorTask(owner_id=1, account_id=own.id, name="同店第二任务")
        other = MonitorTask(owner_id=1, account_id=support.id, name="其他店铺任务")
        session.add_all([first, second, other])
        await session.flush()

        for item_id, title, price, want, age, task, verdict, mark in [
            ("source-one", "抽屉收纳盒", 59.99, 18, 1, first, Verdict.RECOMMEND, UserMark.NONE),
            ("source-two", "桌面收纳盒", 78, 30, 3, first, Verdict.CONDITIONAL, UserMark.NONE),
            ("source-outside", "另一家店收纳盒", 60, 99, 1, other, Verdict.RECOMMEND, UserMark.NONE),
            ("source-excluded", "二手收纳盒", 68, 15, 1, first, Verdict.RECOMMEND, UserMark.NONE),
            ("source-expensive", "大型收纳盒", 120, 15, 1, first, Verdict.RECOMMEND, UserMark.NONE),
            ("source-stale", "薄型收纳盒", 60, 30, 45, first, Verdict.RECOMMEND, UserMark.NONE),
            ("source-ignored", "木质收纳盒", 60, 70, 1, first, Verdict.RECOMMEND, UserMark.IGNORED),
            ("source-own", "本店收纳盒", 65, 90, 1, first, Verdict.RECOMMEND, UserMark.NONE),
        ]:
            seen = now - timedelta(days=age)
            session.add(MarketItemRecord(item_id=item_id, title=title, price=price, want_cnt=want, last_seen_at=seen))
            session.add(
                TaskResult(
                    task_id=task.id,
                    item_id=item_id,
                    stage=ResultStage.EVALUATED,
                    verdict=verdict,
                    mark=mark,
                    need_confirm=["核实供货"],
                    updated_at=seen,
                )
            )
        session.add(
            TaskResult(
                task_id=second.id,
                item_id="source-one",
                stage=ResultStage.EVALUATED,
                verdict=Verdict.RECOMMEND,
                updated_at=now - timedelta(days=2),
            )
        )
        session.add(MyItem(account_id=own.id, item_id="source-own", title="本店收纳盒"))
        await session.commit()

    login = await admin_client.post(
        "/api/v1/auth/login", json={"username": "sourcing-staff", "password": "example-password"}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    base = "/api/v1/operations/workbench"
    recs = f"{base}/candidate-recommendations/{own.id}"
    profile = f"{base}/sourcing-profile/{own.id}"
    assert (await admin_client.get(recs, headers=headers)).json()["configured"] is False
    body = {
        "keywords": ["收纳盒"],
        "excluded_keywords": ["二手"],
        "min_price_cents": 3000,
        "max_price_cents": 10000,
        "target_profit_cents": 1500,
    }
    saved = await admin_client.put(profile, json=body, headers=headers)
    assert saved.status_code == 200, saved.text
    assert (await admin_client.get(profile, headers=headers)).json() == body
    assert (
        await admin_client.get(f"{base}/candidate-recommendations/{support.id}", headers=headers)
    ).status_code == 404
    assert (
        await admin_client.put(f"{base}/sourcing-profile/{support.id}", json=body, headers=headers)
    ).status_code == 404

    response = await admin_client.get(recs, headers=headers)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["sample_count"] == 4 and report["matched_count"] == 2
    assert [item["item_id"] for item in report["items"]] == ["source-one", "source-two"]
    result = report["items"][0]
    assert result["comparison_prices"] == {"min_cents": 5999, "max_cents": 7800, "count": 2}
    assert result["listing_price_cents"] == 5999 and result["max_total_cost_cents"] == 4499
    assert result["browse_count"] is None and result["checks"] == ["核实供货"]
    assert result["candidate_id"] is None
    async with session_factory()() as session:
        assert (await session.get(XyAccount, own.id)).get_settings().auto_reply

    candidates = f"{base}/candidates"
    add = f"{candidates}/from-recommendation"
    shared = (await admin_client.post(candidates, json={"title": "旧共享候选"})).json()
    assert (await admin_client.post(candidates, json={"title": "无归属"}, headers=headers)).status_code == 400
    assert (
        await admin_client.post(candidates, json={"title": "跨店写入", "account_id": support.id}, headers=headers)
    ).status_code == 404
    assert (
        await admin_client.post(
            add, json={"account_id": support.id, "source_item_id": "source-outside"}, headers=headers
        )
    ).status_code == 404
    assert (
        await admin_client.post(add, json={"account_id": own.id, "source_item_id": "source-outside"}, headers=headers)
    ).status_code == 409

    payload = {"account_id": own.id, "source_item_id": "source-one"}
    first_add, second_add = await asyncio.gather(
        admin_client.post(add, json=payload, headers=headers),
        admin_client.post(add, json=payload, headers=headers),
    )
    assert sorted([first_add.status_code, second_add.status_code]) == [200, 201]
    candidate = first_add.json()
    assert candidate["id"] == second_add.json()["id"]
    assert candidate["account_id"] == own.id and candidate["source_item_id"] == "source-one"
    assert candidate["price_cents"] == 5999 and candidate["estimated_profit_cents"] is None
    assert (await admin_client.get(recs, headers=headers)).json()["items"][0]["candidate_id"] == candidate["id"]

    assert (
        await admin_client.put(f"{candidates}/{shared['id']}", json={"title": "修改共享"}, headers=headers)
    ).status_code == 404
    other_item = (await admin_client.post(candidates, json={"account_id": support.id, "title": "另外一家店"})).json()
    assert (
        await admin_client.put(f"{candidates}/{other_item['id']}", json={"title": "跨店修改"}, headers=headers)
    ).status_code == 404
    own_items = (await admin_client.get(candidates, headers=headers)).json()
    assert [item["id"] for item in own_items] == [candidate["id"]]

    edited = await admin_client.put(
        f"{candidates}/{candidate['id']}",
        headers=headers,
        json={
            "title": "抽屉收纳盒",
            "stage": "sampled",
            "next_step": "已核实供货",
            "account_id": support.id,
            "source_item_id": "source-two",
        },
    )
    assert edited.status_code == 200
    assert edited.json()["account_id"] == own.id and edited.json()["source_item_id"] == "source-one"
    assert edited.json()["stage"] == "sampled"

    await admin_client.put(profile, headers=headers, json={**body, "keywords": ["厨具"]})
    retry = await admin_client.post(add, json=payload, headers=headers)
    assert retry.status_code == 200 and retry.json()["id"] == candidate["id"]


async def test_recommendations_include_owner_anonymous_tasks_and_exclude_negative_margin_from_prices(admin_client):
    now = datetime.now(UTC)
    async with session_factory()() as session:
        shop = XyAccount(owner_id=1, unb="anon-rec-shop", device_id="anon-rec-shop")
        session.add(shop)
        await session.flush()
        anon_task = MonitorTask(owner_id=1, account_id=None, name="匿名收纳调研")
        session.add(anon_task)
        await session.flush()
        for item_id, title, price in [
            ("anon-good", "加厚收纳盒", 50.0),
            ("anon-too-cheap", "超便宜收纳盒", 10.0),  # 售价低于目标利润 20 元，不进比价区间
        ]:
            session.add(MarketItemRecord(item_id=item_id, title=title, price=price, want_cnt=20, last_seen_at=now))
            session.add(
                TaskResult(
                    task_id=anon_task.id,
                    item_id=item_id,
                    stage=ResultStage.EVALUATED,
                    verdict=Verdict.RECOMMEND,
                    mark=UserMark.NONE,
                    updated_at=now,
                )
            )
        await session.commit()

    base = "/api/v1/operations/workbench"
    assert (
        await admin_client.put(
            f"{base}/sourcing-profile/{shop.id}",
            json={"keywords": ["收纳盒"], "excluded_keywords": [], "target_profit_cents": 2000},
        )
    ).status_code == 200
    resp = await admin_client.get(f"{base}/candidate-recommendations/{shop.id}")
    assert resp.status_code == 200, resp.text
    report = resp.json()
    assert [item["item_id"] for item in report["items"]] == ["anon-good"]
    assert report["items"][0]["comparison_prices"] == {"min_cents": 5000, "max_cents": 5000, "count": 1}
