from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class NormalizedPayment:
    external_id: str
    wallet: str
    amount_cents: int
    occurred_at: datetime
    payer_name: str | None = None
    operation_number: str | None = None
    intent_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Source:
    id: UUID
    tenant_id: UUID
    branch_id: UUID
    kind: str
    is_primary: bool
    public_key: str | None = None
    last_seen_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Payment:
    id: UUID
    branch_id: UUID
    wallet: str
    amount_cents: int
    status: str
    customer_id: UUID | None
    payer_name_enc: bytes | None
    payer_name_hmac: bytes | None
    occurred_at: datetime
    version: int
    booking_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Intent:
    id: UUID
    branch_id: UUID
    customer_id: UUID
    amount_cents: int
    status: str
    expires_at: datetime
    booking_id: UUID | None = None
    cash: bool = False
