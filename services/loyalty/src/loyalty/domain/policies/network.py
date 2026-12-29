from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Agreement:
    id: UUID
    issuer_id: UUID
    receiver_id: UUID
    issuer_name: str
    receiver_name: str | None
    cents_per_point: int
    exposure_limit_cents: int
    terms_version: str
    version: int
    status: str


def transfer(agreement: Agreement, value: int) -> dict[UUID, int]:
    return {agreement.issuer_id: -value, agreement.receiver_id: value}


def within_exposure(agreement: Agreement, outstanding: int, value: int) -> bool:
    return outstanding + value <= agreement.exposure_limit_cents
