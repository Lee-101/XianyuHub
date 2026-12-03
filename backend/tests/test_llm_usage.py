import asyncio
import socket
from decimal import Decimal
from unittest.mock import AsyncMock

import httpx
import pytest
import respx

from app.core.crypto import get_vault
from app.core.db import session_factory
from app.domains.system import llm_usage
from app.domains.system.models import LlmProvider

_BILLING = {
    "enabled": True,
    "base_url": "https://billing.example.com",
    "user_id": "42",
    "access_token": "billing-test-token",
    "refresh_minutes": 0,
}


@pytest.fixture
async def public_dns(monkeypatch):
    fake_dns = AsyncMock(return_value=[(socket.AF_INET, 0, 0, "", ("93.184.215.14", 443))])
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_dns)
    return fake_dns


@respx.mock
async def test_account_amounts_and_partial_periods(public_dns):
    account = respx.get("https://93.184.215.14/api/user/self").respond(
        json={"success": True, "data": {"quota": 1_500_000, "used_quota": 500_000}},
    )
    stat_requests = []

    def stats(request: httpx.Request):
        stat_requests.append(request)
        interval = int(request.url.params["end_timestamp"]) - int(request.url.params["start_timestamp"])
        if interval < 86400:
            return httpx.Response(200, json={"success": True, "data": {"quota": 125_000}})
        return httpx.Response(404)

    respx.get(host="93.184.215.14", path="/api/log/self/stat").mock(side_effect=stats)
    snapshot = await llm_usage._read_usage(llm_usage.UsageInput.model_validate(_BILLING))

    assert snapshot.balance == 3 and snapshot.total_spending == 1
    assert snapshot.today_spending == Decimal("0.25") and snapshot.seven_day_spending is None
    assert snapshot.updated_at and snapshot.error
    request = account.calls.last.request
    assert request.headers["Host"] == "billing.example.com"
    assert request.headers["Authorization"] == "Bearer billing-test-token"
    assert request.headers["New-Api-User"] == "42"
    assert request.extensions["sni_hostname"] == "billing.example.com"
    assert len(stat_requests) == 2 and all(r.url.params["type"] == "2" for r in stat_requests)
    starts = sorted(int(r.url.params["start_timestamp"]) for r in stat_requests)
    assert starts[1] - starts[0] == 6 * 86400
    assert (starts[1] + 8 * 3600) % 86400 == 0
    public_dns.assert_awaited_once()


@respx.mock
async def test_private_dns_and_redirect_are_blocked(public_dns):
    config = llm_usage.UsageInput.model_validate(_BILLING)
    redirect = respx.get("https://93.184.215.14/api/user/self").respond(
        302, headers={"Location": "https://another.example.com"},
    )
    assert "HTTP 302" in (await llm_usage._read_usage(config)).error
    assert redirect.call_count == 1 and respx.calls.call_count == 1
    public_dns.return_value.append((socket.AF_INET, 0, 0, "", ("127.0.0.1", 443)))
    assert "公网" in (await llm_usage._read_usage(config)).error
    assert redirect.call_count == 1 and respx.calls.call_count == 1


async def test_configuration_is_admin_only_encrypted_and_manual(admin_client, monkeypatch):
    created = await admin_client.post("/api/v1/llm/providers", json={"name": "Test billing provider"})
    assert created.status_code == 201
    pid = created.json()["id"]
    root = f"/api/v1/llm/providers/{pid}"
    config_url = f"{root}/usage-config"
    initial = (await admin_client.get(config_url)).json()
    assert not initial["enabled"] and not initial["has_access_token"]
    sample = llm_usage.UsageSnapshot(
        checked_at=llm_usage.datetime.now(llm_usage.UTC), balance=Decimal("0"),
    )
    query = AsyncMock(return_value=sample)
    monkeypatch.setattr(llm_usage, "_read_usage", query)
    probe = await admin_client.post(f"{root}/usage-test", json=_BILLING)
    assert probe.status_code == 200
    assert (await admin_client.get(config_url)).json() == initial
    query.reset_mock()

    saved = await admin_client.put(config_url, json=_BILLING)
    assert saved.status_code == 200 and saved.json()["has_access_token"]
    assert _BILLING["access_token"] not in saved.text
    async with session_factory()() as session:
        row = await session.get(LlmProvider, pid)
        assert _BILLING["access_token"] not in row.usage_query_enc
        assert _BILLING["access_token"] in get_vault().decrypt(row.usage_query_enc)
    usage = "/api/v1/llm/usage"
    assert (await admin_client.get(usage)).json()[0]["snapshot"] is None
    query.assert_not_awaited()
    manual = await admin_client.post(f"{root}/usage-refresh")
    assert manual.status_code == 200 and manual.json()["balance"] == "0"
    assert (await admin_client.get(usage)).json()[0]["snapshot"]["balance"] == "0"
    query.assert_awaited_once()

    without_token = {key: val for key, val in _BILLING.items() if key != "access_token"}
    bad_address = {**without_token, "base_url": "https://different.example.com"}
    assert (await admin_client.put(config_url, json=bad_address)).status_code == 400
    saved = await admin_client.put(config_url, json={**without_token, "refresh_minutes": 5})
    assert saved.status_code == 200 and saved.json()["has_access_token"]
    query.reset_mock()
    await admin_client.get(usage)
    await admin_client.get(usage)
    query.assert_awaited_once()

    admin_client.headers.pop("Authorization")
    assert (await admin_client.get(usage)).status_code == 401
    assert (await admin_client.put(config_url, json=_BILLING)).status_code == 401
