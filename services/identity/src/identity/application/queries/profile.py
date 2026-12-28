from dataclasses import dataclass
from uuid import UUID

from identity.application.errors import NotFound
from identity.application.ports.store import Scopes
from identity.application.ports.tools import Tools
from identity.domain.policies.contact import mask_phone


@dataclass(frozen=True, slots=True)
class Business:
    tenant_id: UUID
    name: str
    marketing: bool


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
        businesses = []
        for tenant in await store.customer_tenants(customer_id):
            consent = await store.latest_consent(customer_id, "MARKETING", tenant.id)
            businesses.append(Business(tenant.id, tenant.name, bool(consent and consent.granted)))
    phone = tools.cipher.open("customer", "phone_enc", customer.id, customer.phone_enc)
    return Profile(customer.id, mask_phone(phone), businesses)
