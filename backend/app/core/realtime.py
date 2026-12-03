"""前端实时推送（WebSocket）：按账号访问权限把事件推给已连接的管理台用户。"""

import asyncio
import contextlib
import json
from dataclasses import dataclass
from typing import Any

from fastapi import WebSocket
from loguru import logger
from sqlalchemy import and_, false, or_, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import session_factory
from app.domains.account.models import AccountGrant, StoreRole, XyAccount
from app.domains.system.models import Role, User


@dataclass(eq=False)
class _Conn:
    ws: WebSocket
    user_id: int


class RealtimeHub:
    send_timeout: float = 3.0

    def __init__(self) -> None:
        self._conns: set[_Conn] = set()
        self._lock = asyncio.Lock()
        self.bridge: Any = None  # 分离部署时把 Worker 的推送转发给 API 进程

    async def add(self, ws: WebSocket, user_id: int) -> _Conn:
        conn = _Conn(ws, user_id)
        async with self._lock:
            self._conns.add(conn)
        return conn

    async def remove(self, conn: _Conn) -> None:
        async with self._lock:
            self._conns.discard(conn)

    @property
    def size(self) -> int:
        return len(self._conns)

    async def publish(
        self,
        event: str,
        data: dict[str, Any],
        *,
        account_id: int | None = None,
        user_id: int | None = None,
        remote: bool = False,
    ) -> None:
        if self.bridge is not None and not remote:
            with contextlib.suppress(Exception):
                await self.bridge.broadcast_hub(
                    {"event": event, "data": data, "account_id": account_id, "user_id": user_id}
                )
        recipients = [conn for conn in self._conns if user_id is None or conn.user_id == user_id]
        if not recipients:
            return
        policy = User.role != Role.STAFF
        if account_id is not None:
            # Check the current grant for connected tabs, including events forwarded by another process.
            owners = select(XyAccount.owner_id).where(XyAccount.id == account_id)
            grants = select(AccountGrant.user_id).where(AccountGrant.account_id == account_id)
            allowed_role = {"message": StoreRole.SUPPORT, "order": StoreRole.OPERATIONS}.get(event)
            staff = User.id.in_(grants.where(AccountGrant.store_role == allowed_role)) if allowed_role else false()
            policy = or_(
                User.role == Role.ADMIN,
                and_(User.role != Role.STAFF, or_(User.id.in_(owners), User.id.in_(grants.where(AccountGrant.store_role.is_(None))))),
                and_(User.role == Role.STAFF, staff),
            )
        eligible = select(User.id).where(User.id.in_({conn.user_id for conn in recipients}), User.is_active.is_(True), policy)
        try:
            async with session_factory()() as session:
                allowed = set((await session.scalars(eligible)).all())
        except SQLAlchemyError:
            logger.warning("实时消息授权查询失败，本次推送已跳过 account_id={}", account_id)
            return
        payload = json.dumps({"event": event, "data": data}, ensure_ascii=False, default=str)
        targets = [conn for conn in recipients if conn.user_id in allowed]
        if not targets:
            return

        async def _send_one(conn: _Conn) -> None:
            try:
                await asyncio.wait_for(conn.ws.send_text(payload), timeout=self.send_timeout)
            except Exception:  # noqa: BLE001
                with contextlib.suppress(Exception):
                    await self.remove(conn)

        await asyncio.gather(*(_send_one(conn) for conn in targets))


hub = RealtimeHub()
