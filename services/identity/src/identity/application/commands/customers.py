from typing import Literal
from uuid import UUID, uuid7

from identity.application.commands.challenges import issue_code, payload_of, settle
from identity.application.commands.sessions import Session, start_session
from identity.application.errors import AuthenticationFailed, NotFound
from identity.application.ports.store import Scopes, Store
from identity.application.ports.tools import Tools
from identity.domain.entities.models import Challenge, Consent, Purpose, Role
from identity.domain.events import ConsentChanged, CustomerErased, CustomerRegistered


async def request_otp(scopes: Scopes, tools: Tools, phone: str) -> Challenge:
    async with scopes.auth() as store:
        challenge, code = await issue_code(store, tools, Purpose.CUSTOMER_OTP, payload=phone)
    await tools.sender.send_sms(phone, f"Tu código es {code}. Vence en 5 minutos. No lo compartas.")
    return challenge


async def _verified_phone(store: Store, tools: Tools, challenge_id: UUID, code: str) -> str | None:
    challenge = await store.lock_challenge(challenge_id, Purpose.CUSTOMER_OTP)
    if challenge is None or not await settle(store, tools, challenge, code):
        return None
    return payload_of(tools, challenge)


async def _join(store: Store, customer_id: UUID, tenant_id: UUID, branch_id: UUID) -> None:
    if await store.join_tenant(tenant_id, customer_id, branch_id):
        await store.emit_customer(
            [tenant_id], customer_id, CustomerRegistered(customer_id, branch_id)
        )


async def _enter(
    store: Store, tools: Tools, phone: str, policy_version: str, branch_code: str | None
) -> Session:
    new_id = uuid7()
    customer = await store.open_customer(
        new_id,
        tools.cipher.seal("customer", "phone_enc", new_id, phone),
        tools.index.digest("phone", phone),
    )
    latest = await store.latest_consent(customer.id, "SERVICE", None)
    if latest is None or latest.policy_version != policy_version:
        await store.add_consent(Consent(customer.id, "SERVICE", True, policy_version, "PWA"))
    branch = await store.branch_by_code(branch_code) if branch_code else None
    if branch is not None:
        await _join(store, customer.id, branch.tenant_id, branch.id)
    return await start_session(store, tools, customer.id, Role.CUSTOMER)


async def verify_otp(
    scopes: Scopes,
    tools: Tools,
    challenge_id: UUID,
    code: str,
    policy_version: str,
    branch_code: str | None,
) -> Session:
    async with scopes.auth() as store:
        phone = await _verified_phone(store, tools, challenge_id, code)
        session = await _enter(store, tools, phone, policy_version, branch_code) if phone else None
    if session is None:
        raise AuthenticationFailed
    return session


async def join_business(scopes: Scopes, customer_id: UUID, branch_code: str) -> UUID:
    async with scopes.auth() as store:
        branch = await store.branch_by_code(branch_code)
    if branch is None:
        raise NotFound
    async with scopes.customer(customer_id) as store:
        if await store.customer(customer_id) is None:
            raise NotFound
        await _join(store, customer_id, branch.tenant_id, branch.id)
    return branch.tenant_id


async def set_consent(
    scopes: Scopes,
    customer_id: UUID,
    tenant_id: UUID,
    purpose: Literal["MARKETING", "LOCATION"],
    granted: bool,
    policy_version: str,
) -> None:
    async with scopes.customer(customer_id) as store:
        await store.lock_customer(customer_id)
        if tenant_id not in {tenant.id for tenant in await store.customer_tenants(customer_id)}:
            raise NotFound
        latest = await store.latest_consent(customer_id, purpose, tenant_id)
        if latest and (latest.granted, latest.policy_version) == (granted, policy_version):
            return
        if latest is None and not granted:
            return
        await store.add_consent(
            Consent(customer_id, purpose, granted, policy_version, "PWA", tenant_id)
        )
        await store.emit_customer(
            [tenant_id],
            customer_id,
            ConsentChanged(customer_id, purpose, granted, policy_version),
        )


async def erase_customer(
    scopes: Scopes, tools: Tools, customer_id: UUID, challenge_id: UUID, code: str
) -> None:
    async with scopes.auth() as store:
        phone = await _verified_phone(store, tools, challenge_id, code)
        owner = await store.customer_by_phone(tools.index.digest("phone", phone)) if phone else None
    if owner != customer_id:
        raise AuthenticationFailed
    async with scopes.customer(customer_id) as store:
        tenants = [tenant.id for tenant in await store.customer_tenants(customer_id)]
        if await store.erase_customer(customer_id):
            await store.revoke_subject(customer_id)
            await store.audit(customer_id, "customer.erase", customer_id, None)
            await store.emit_customer(tenants, customer_id, CustomerErased(customer_id))
