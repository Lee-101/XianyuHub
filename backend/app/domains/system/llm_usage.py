"""Read balances and account spending from a separately configured NewAPI console."""

import asyncio
import ipaddress
import socket
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from json import dumps
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Body, HTTPException
from pydantic import BaseModel, Field, SecretStr, ValidationError
from sqlalchemy import select

from app.core.crypto import get_vault
from app.core.deps import AdminUser, SessionDep
from app.domains.system.audit import record_audit
from app.domains.system.models import LlmProvider

router = APIRouter()
_BEIJING = timezone(timedelta(hours=8))
_REQUEST_INTERVAL = timedelta(seconds=3)


class UsageSettings(BaseModel):
    enabled: bool = False
    template: Literal["newapi"] = "newapi"
    base_url: str = Field(default="", max_length=256)
    user_id: str = Field(default="", pattern=r"^[0-9]{0,20}$")
    timeout_seconds: int = Field(default=10, ge=1, le=30)
    refresh_minutes: int = Field(default=5, ge=0, le=1440)
    quota_per_unit: int = Field(default=500_000, gt=0, le=1_000_000_000)
    currency: Literal["USD", "CNY", "EUR", "credits"] = "USD"


class UsageInput(UsageSettings):
    access_token: SecretStr | None = None


class PublicSettings(UsageSettings):
    has_access_token: bool = False


class UsageSnapshot(BaseModel):
    checked_at: datetime
    updated_at: datetime | None = None
    balance: Decimal | None = None
    total_spending: Decimal | None = None
    today_spending: Decimal | None = None
    seven_day_spending: Decimal | None = None
    error: str | None = None


class ProviderUsage(BaseModel):
    provider_id: int
    provider_name: str
    currency: str
    refresh_minutes: int
    snapshot: UsageSnapshot | None = None


class UsageError(Exception):
    pass


def _origin(value: str) -> httpx.URL:
    try:
        url = httpx.URL(value)
        if (
            url.scheme == "https"
            and url.host
            and not url.userinfo
            and url.raw_path == b"/"
            and not url.fragment
            and url.port is None
        ):
            return url
    except (httpx.InvalidURL, ValueError):
        pass
    raise UsageError("请求地址须为 HTTPS 控制台根地址，例如 https://console.example.com")


async def _public_endpoint(origin: httpx.URL) -> httpx.URL:
    addresses = await asyncio.get_running_loop().getaddrinfo(
        origin.raw_host.decode("ascii"), 443, type=socket.SOCK_STREAM,
    )
    ips = [ipaddress.ip_address(entry[4][0]) for entry in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise UsageError("用量查询仅支持公网 HTTPS 地址")
    # Pin the verified address for the TCP connection. TLS still validates the configured hostname.
    return origin.copy_with(host=str(next((ip for ip in ips if ip.version == 4), ips[0])))


async def _newapi_get(
    client: httpx.AsyncClient, endpoint: httpx.URL, hostname: str, path: str, **params: int,
) -> dict:
    response = await client.get(
        endpoint.copy_with(path=path), params=params, extensions={"sni_hostname": hostname},
    )
    if response.status_code in {401, 403}:
        raise UsageError("服务商拒绝认证，请核对系统访问令牌和用户 ID")
    if not response.is_success:
        raise UsageError(f"服务商用量接口返回 HTTP {response.status_code}")
    try:
        result = response.json()
    except (ValueError, UnicodeError):
        raise UsageError("服务商返回的内容不符合 NewAPI 格式") from None
    if not isinstance(result, dict) or result.get("success") is not True or not isinstance(result.get("data"), dict):
        raise UsageError("服务商未返回 NewAPI 用量数据，请核对请求地址、令牌和用户 ID")
    return result["data"]


def _amount(data: dict, field: str, divisor: int) -> Decimal | None:
    value = data.get(field)
    if type(value) is not int:
        return None
    return Decimal(value) / divisor


async def _read_usage(config: UsageInput, previous: UsageSnapshot | None = None) -> UsageSnapshot:
    now = datetime.now(UTC)
    today = now.astimezone(_BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
    sample = previous.model_copy(update={"checked_at": now}) if previous else UsageSnapshot(checked_at=now)
    try:
        async with asyncio.timeout(config.timeout_seconds):
            origin = _origin(config.base_url)
            endpoint = await _public_endpoint(origin)
            hostname = origin.raw_host.decode("ascii")
            assert config.access_token is not None
            async with httpx.AsyncClient(
                follow_redirects=False,
                trust_env=False,
                timeout=config.timeout_seconds,
                headers={
                    "Host": hostname,
                    "Authorization": f"Bearer {config.access_token.get_secret_value()}",
                    "New-Api-User": config.user_id,
                },
            ) as client:
                account = await _newapi_get(client, endpoint, hostname, "/api/user/self")
                divisor = config.quota_per_unit
                balance = _amount(account, "quota", divisor)
                total = _amount(account, "used_quota", divisor)
                if balance is None and total is None:
                    raise UsageError("服务商未返回余额或累计消费字段")
                sample = UsageSnapshot(
                    checked_at=now, updated_at=datetime.now(UTC), balance=balance, total_spending=total,
                )
                totals = await asyncio.gather(*(
                    _newapi_get(
                        client, endpoint, hostname, "/api/log/self/stat", type=2,
                        start_timestamp=int(start.timestamp()), end_timestamp=int(now.timestamp()),
                    )
                    for start in (today, today - timedelta(days=6))
                ), return_exceptions=True)
                daily, weekly = (_amount(data, "quota", divisor) if isinstance(data, dict) else None for data in totals)
                sample.today_spending = daily
                sample.seven_day_spending = weekly
                if daily is None or weekly is None:
                    sample.error = "服务商未提供完整的分时段消费，已显示可用数据"
    except UsageError as exc:
        sample.error = str(exc)
    except (TimeoutError, httpx.TimeoutException):
        sample.error = "服务商用量查询超时"
    except (httpx.HTTPError, OSError):
        sample.error = "无法连接服务商用量接口"
    return sample


def _saved_config(ciphertext: str | None) -> UsageInput:
    value = get_vault().decrypt(ciphertext)
    return UsageInput.model_validate_json(value) if value else UsageInput()


def _public(config: UsageInput) -> PublicSettings:
    return PublicSettings(
        **config.model_dump(exclude={"access_token"}), has_access_token=bool(config.access_token),
    )


def _updated_config(body: Any, saved: UsageInput, *, for_test: bool = False) -> UsageInput:
    try:
        config = UsageInput.model_validate(body)
    except ValidationError:
        raise HTTPException(422, "用量查询设置格式不正确，请核对表单字段") from None
    config.base_url = config.base_url.strip()
    if config.base_url:
        try:
            config.base_url = str(_origin(config.base_url)).rstrip("/")
        except UsageError as exc:
            raise HTTPException(400, str(exc)) from None
    token = config.access_token.get_secret_value().strip() if config.access_token else ""
    if token and (len(token) > 2048 or not token.isascii() or not token.isprintable() or " " in token):
        raise HTTPException(400, "系统访问令牌格式不正确")
    config.access_token = SecretStr(token) if token else (
        saved.access_token if config.base_url == saved.base_url else None
    )
    if (config.enabled or for_test) and not (config.base_url and config.user_id and config.access_token):
        raise HTTPException(400, "请填写请求地址、数字用户 ID 和系统访问令牌。更换地址时需重新填写令牌")
    return config


async def _provider(session: SessionDep, provider_id: int, *, lock: bool = False) -> LlmProvider:
    provider = await session.get(LlmProvider, provider_id, with_for_update=lock)
    if provider is None:
        raise HTTPException(404, "服务商不存在")
    return provider


# Cache by the encrypted configuration to avoid displaying amounts from old credentials.
_samples: dict[int, tuple[str, UsageSnapshot]] = {}
_pending: dict[tuple[int, str], asyncio.Task[UsageSnapshot]] = {}


async def _snapshot(
    provider_id: int, ciphertext: str, config: UsageInput, *, force: bool = False,
) -> UsageSnapshot | None:
    cache = _samples.get(provider_id)
    previous = cache[1] if cache and cache[0] == ciphertext else None
    if not force and config.refresh_minutes == 0:
        return previous
    interval = _REQUEST_INTERVAL if force else timedelta(minutes=config.refresh_minutes)
    if previous and datetime.now(UTC) - previous.checked_at < interval:
        return previous
    key = (provider_id, ciphertext)
    pending = _pending.get(key)
    if pending is None:
        async def query() -> UsageSnapshot:
            try:
                sample = await _read_usage(config, previous)
                _samples[provider_id] = (ciphertext, sample)
                return sample
            finally:
                _pending.pop(key, None)

        pending = asyncio.create_task(query())
        _pending[key] = pending
    return await asyncio.shield(pending)


@router.get("/providers/{provider_id}/usage-config")
async def get_usage_config(provider_id: int, _: AdminUser, session: SessionDep) -> PublicSettings:
    provider = await _provider(session, provider_id)
    return _public(_saved_config(provider.usage_query_enc))


@router.put("/providers/{provider_id}/usage-config")
async def save_usage_config(
    provider_id: int, body: Annotated[Any, Body()], admin: AdminUser, session: SessionDep,
) -> PublicSettings:
    provider = await _provider(session, provider_id, lock=True)
    config = _updated_config(body, _saved_config(provider.usage_query_enc))
    payload = config.model_dump(mode="json", exclude={"access_token"})
    payload["access_token"] = config.access_token.get_secret_value() if config.access_token else None
    # SecretStr intentionally redacts serialization. Use the explicit payload for encrypted storage.
    provider.usage_query_enc = get_vault().encrypt(dumps(payload))
    await record_audit(
        "llm.usage_config.update", session=session, user_id=admin.id, actor_type="human",
        target_type="llm_provider", target_id=provider_id, detail={"enabled": config.enabled},
    )
    await session.commit()
    _samples.pop(provider_id, None)
    return _public(config)


@router.post("/providers/{provider_id}/usage-test")
async def test_usage_config(
    provider_id: int, body: Annotated[Any, Body()], _: AdminUser, session: SessionDep,
) -> UsageSnapshot:
    provider = await _provider(session, provider_id)
    config = _updated_config(body, _saved_config(provider.usage_query_enc), for_test=True)
    await session.rollback()
    return await _read_usage(config)


@router.get("/usage")
async def list_usage(_: AdminUser, session: SessionDep) -> list[ProviderUsage]:
    records = (await session.execute(
        select(LlmProvider.id, LlmProvider.name, LlmProvider.usage_query_enc)
        .where(LlmProvider.usage_query_enc.is_not(None)).order_by(LlmProvider.id)
    )).all()
    await session.rollback()
    active = [(pid, name, encrypted, _saved_config(encrypted)) for pid, name, encrypted in records if encrypted]
    active = [row for row in active if row[3].enabled]
    snapshots = await asyncio.gather(*(_snapshot(pid, encrypted, config) for pid, _, encrypted, config in active))
    return [
        ProviderUsage(provider_id=pid, provider_name=name, currency=config.currency,
                      refresh_minutes=config.refresh_minutes, snapshot=snapshot)
        for (pid, name, _, config), snapshot in zip(active, snapshots, strict=True)
    ]


@router.post("/providers/{provider_id}/usage-refresh")
async def refresh_usage(provider_id: int, _: AdminUser, session: SessionDep) -> UsageSnapshot:
    provider = await _provider(session, provider_id)
    encrypted = provider.usage_query_enc
    config = _saved_config(encrypted)
    await session.rollback()
    if not encrypted or not config.enabled:
        raise HTTPException(400, "请先启用该服务商的用量查询")
    snapshot = await _snapshot(provider_id, encrypted, config, force=True)
    assert snapshot is not None
    return snapshot
