from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from loyalty.domain.entities.design import CardDesign
from loyalty.domain.policies.network import Agreement


@dataclass(frozen=True, slots=True)
class CardReward:
    id: UUID
    name: str
    cost: int
    available: bool


@dataclass(frozen=True, slots=True)
class Card:
    account_id: UUID
    tenant_id: UUID
    program_name: str
    kind: str
    balance: int
    rewards: list[CardReward]
    design: CardDesign
    logo_id: UUID | None


class CardReader(Protocol):
    async def logo(self, logo_id: UUID) -> bytes | None: ...
    async def cards(self, customer_id: UUID) -> list[Card]: ...
    async def network_options(self, customer_id: UUID) -> list[Agreement]: ...
