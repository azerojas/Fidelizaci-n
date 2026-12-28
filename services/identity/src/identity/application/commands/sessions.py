import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from identity.application.errors import AuthenticationFailed
from identity.application.ports.store import Scopes, Store
from identity.application.ports.tools import Tools
from identity.domain.entities.models import Family, Role, StaffStatus

LIFETIME = {
    Role.OWNER: timedelta(hours=12),
    Role.ADMIN: timedelta(hours=12),
    Role.CASHIER: timedelta(hours=12),
    Role.CUSTOMER: timedelta(days=90),
}


@dataclass(frozen=True, slots=True)
class Session:
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime


async def _issue(store: Store, tools: Tools, family: Family) -> Session | None:
    branch_id = linked = None
    if family.role is Role.CUSTOMER:
        if await store.customer(family.subject_id) is None:
            return None
    else:
        found = await store.credentials(family.subject_id)
        if found is None or found.staff.status is not StaffStatus.ACTIVE:
            return None
        branch_id = found.staff.branch_id
        if found.phone_hmac:
            linked = await store.customer_by_phone(found.phone_hmac)
        if family.role is Role.CASHIER:
            device = await store.device(family.device_id) if family.device_id else None
            if device is None or device.status != "ACTIVE" or device.branch_id != branch_id:
                return None
    refresh = secrets.token_urlsafe(32)
    await store.add_refresh(tools.index.digest("refresh", refresh), family.id)
    access, expires_at = tools.access.issue(
        family.subject_id, family.role, family.tenant_id, branch_id, linked
    )
    return Session(access, expires_at, refresh, family.expires_at)


async def start_session(
    store: Store,
    tools: Tools,
    subject_id: UUID,
    role: Role,
    tenant_id: UUID | None = None,
    device_id: UUID | None = None,
) -> Session:
    family = Family(
        uuid7(), subject_id, role, datetime.now(UTC) + LIFETIME[role], tenant_id, device_id
    )
    await store.add_family(family)
    await store.audit(subject_id, "session.start", family.id, tenant_id)
    session = await _issue(store, tools, family)
    if session is None:
        raise AuthenticationFailed
    return session


async def refresh_session(scopes: Scopes, tools: Tools, token: str) -> Session:
    digest = tools.index.digest("refresh", token)
    session = None
    async with scopes.auth() as store:
        found = await store.lock_refresh(digest)
        if found is not None:
            family, used = found
            if used:
                await store.audit(
                    family.subject_id, "session.reuse_detected", family.id, family.tenant_id
                )
            else:
                await store.use_refresh(digest)
                session = await _issue(store, tools, family)
            if session is None:
                await store.revoke_family(family.id)
    if session is None:
        raise AuthenticationFailed
    return session


async def end_session(scopes: Scopes, tools: Tools, token: str) -> None:
    async with scopes.auth() as store:
        found = await store.lock_refresh(tools.index.digest("refresh", token))
        if found is not None:
            await store.revoke_family(found[0].id)
