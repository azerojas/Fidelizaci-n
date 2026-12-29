from dataclasses import dataclass
from urllib.parse import quote
from uuid import UUID

from identity.application.errors import NotFound
from identity.application.ports.store import Scopes
from identity.application.ports.tools import Tools
from identity.domain.entities.models import Branch
from identity.domain.policies.contact import mask_phone


@dataclass(frozen=True, slots=True)
class Business:
    tenant_id: UUID
    name: str
    category: str
    marketing: bool
    location: bool


@dataclass(frozen=True, slots=True)
class Profile:
    id: UUID
    phone: str
    businesses: list[Business]


async def customer_profile(scopes: Scopes, tools: Tools, customer_id: UUID) -> Profile:
    async with scopes.customer(customer_id) as store:
        customer = await store.customer(customer_id)
        if customer is None:
            raise NotFound
        tenants = await store.customer_tenants(customer_id)
        granted = await store.granted_consents(customer_id)
    businesses = [
        Business(
            tenant.id,
            tenant.name,
            tenant.category,
            (tenant.id, "MARKETING") in granted,
            (tenant.id, "LOCATION") in granted,
        )
        for tenant in tenants
    ]
    phone = tools.cipher.open("customer", "phone_enc", customer.id, customer.phone_enc)
    return Profile(customer.id, mask_phone(phone), businesses)


async def business_branches(
    scopes: Scopes, tools: Tools, customer_id: UUID, tenant_id: UUID
) -> list[tuple[Branch, str]]:
    async with scopes.auth() as store:
        joined = {tenant.id for tenant in await store.customer_tenants(customer_id)}
        if tenant_id not in joined:
            raise NotFound
        branches = await store.branches(tenant_id)
    return [(item, tools.access.issue_branch(tenant_id, item.id)) for item in branches]


async def whatsapp_link(
    scopes: Scopes, tools: Tools, tenant_id: UUID, actor_id: UUID, customer_id: UUID, message: str
) -> str:
    async with scopes.auth() as store:
        consent = await store.latest_consent(customer_id, "MARKETING", tenant_id)
        customer = await store.customer(customer_id)
        if consent is None or not consent.granted or customer is None:
            raise NotFound
        await store.audit(actor_id, "customer.reveal_phone", customer_id, tenant_id)
    phone = tools.cipher.open("customer", "phone_enc", customer.id, customer.phone_enc)
    return f"https://wa.me/{phone.removeprefix('+')}?text={quote(message)}"
