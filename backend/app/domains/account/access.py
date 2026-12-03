from collections.abc import Callable
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.account.models import AccountGrant, StoreRole, XyAccount
from app.domains.system.models import Role, User

StaffAccess = Literal["identity", "support", "operations"]


def staff_route(access: StaffAccess):
    """Unmarked routes remain unavailable to store staff."""

    def mark(endpoint: Callable):
        endpoint.staff_access = access
        return endpoint

    return mark


def grant_condition(access: StaffAccess):
    if access == "identity":
        return AccountGrant.store_role.in_(list(StoreRole))
    return AccountGrant.store_role == access


async def staff_store_roles(session: AsyncSession, user_id: int) -> dict[int, str]:
    rows = await session.execute(
        select(AccountGrant.account_id, AccountGrant.store_role).where(
            AccountGrant.user_id == user_id, grant_condition("identity")
        )
    )
    return dict(rows.all())


async def accessible_account_ids(
    session: AsyncSession, user: User, access: StaffAccess = "operations"
) -> list[int] | None:
    if user.role == Role.ADMIN:
        return None
    grants = select(AccountGrant.account_id).where(AccountGrant.user_id == user.id)
    if user.role == Role.STAFF:
        return list((await session.scalars(grants.where(grant_condition(access)))).all())
    owned_or_granted = or_(XyAccount.owner_id == user.id, XyAccount.id.in_(grants.where(AccountGrant.store_role.is_(None))))
    return list((await session.scalars(select(XyAccount.id).where(owned_or_granted))).all())


async def get_account_for(
    session: AsyncSession, user: User, account_id: int, access: StaffAccess = "operations"
) -> XyAccount:
    allowed = await accessible_account_ids(session, user, access)
    if allowed is not None and account_id not in allowed:
        raise HTTPException(404, "账号不存在")
    account = await session.get(XyAccount, account_id)
    if account is None:
        raise HTTPException(404, "账号不存在")
    return account
