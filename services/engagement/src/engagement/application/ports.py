from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Promotion:
    id: UUID
    title: str
    body: str
    segment: str
    threshold: int
    use_control: bool
    status: str
    scheduled_at: datetime


@dataclass(frozen=True, slots=True)
class Delivery:
    id: UUID
    promotion_id: UUID
    customer_id: UUID
    is_control: bool


class Repository(Protocol):
    tenant_id: UUID

    async def lock(self, name: str) -> None: ...
    async def claim_event(self, event_id: UUID) -> bool: ...
    async def emit(
        self, kind: str, aggregate_id: UUID, version: int, data: dict[str, Any]
    ) -> None: ...
    async def lock_promotion(self, promotion_id: UUID) -> Promotion | None: ...
    async def set_promotion_status(self, promotion_id: UUID, status: str) -> None: ...
    async def audience(self, promotion: Promotion, limit: int) -> list[UUID]: ...
    async def add_delivery(self, delivery: Delivery) -> None: ...
    async def add_notice(
        self, customer_id: UUID, kind: str, title: str, body: str, promotion_id: UUID | None
    ) -> None: ...
    async def set_consent(self, customer_id: UUID, granted: bool, version: int) -> None: ...
    async def set_balance(self, customer_id: UUID, balance: int, version: int) -> None: ...
    async def erase(self, customer_id: UUID) -> None: ...
    async def add_payment(
        self, payment_id: UUID, customer_id: UUID, amount: int, moment: datetime
    ) -> bool: ...
    async def refund_payment(self, payment_id: UUID) -> None: ...
    async def convert(
        self, customer_id: UUID, payment_id: UUID, amount: int, moment: datetime
    ) -> Delivery | None: ...
