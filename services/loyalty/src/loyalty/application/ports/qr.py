from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class CardToken:
    jti: UUID
    customer_id: UUID
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class RedemptionToken:
    jti: UUID
    customer_id: UUID
    tenant_id: UUID
    reward_id: UUID
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class NetworkToken:
    jti: UUID
    customer_id: UUID
    agreement_id: UUID
    account_id: UUID
    points: int
    expires_at: datetime


class QrTokens(Protocol):
    def issue_network(
        self, customer_id: UUID, agreement_id: UUID, account_id: UUID, points: int
    ) -> tuple[str, datetime]: ...
    def read_network(self, token: str) -> NetworkToken: ...
    def issue_card(self, customer_id: UUID) -> tuple[str, datetime]: ...
    def issue_redemption(
        self, customer_id: UUID, tenant_id: UUID, reward_id: UUID
    ) -> tuple[str, datetime]: ...
    def read_card(self, token: str) -> CardToken: ...
    def read_redemption(self, token: str) -> RedemptionToken: ...
