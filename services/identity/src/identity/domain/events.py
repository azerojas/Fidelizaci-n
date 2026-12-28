from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class TenantCreated:
    category: str


@dataclass(frozen=True, slots=True)
class CustomerRegistered:
    customer_id: UUID
    branch_id: UUID


@dataclass(frozen=True, slots=True)
class ConsentChanged:
    customer_id: UUID
    purpose: str
    granted: bool
    policy_version: str


@dataclass(frozen=True, slots=True)
class CustomerErased:
    customer_id: UUID


DomainEvent = TenantCreated | CustomerRegistered | ConsentChanged | CustomerErased

EVENT_TYPES: dict[type[DomainEvent], str] = {
    TenantCreated: "tenant.created",
    CustomerRegistered: "customer.registered",
    ConsentChanged: "consent.changed",
    CustomerErased: "customer.erased",
}
