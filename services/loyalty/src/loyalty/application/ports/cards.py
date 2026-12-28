from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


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


class CardReader(Protocol):
    async def cards(self, customer_id: UUID) -> list[Card]: ...
