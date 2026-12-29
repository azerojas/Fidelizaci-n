from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class StampGranted:
    account_id: UUID
    customer_id: UUID
    program_id: UUID
    source_type: str
    source_id: UUID
    units: int
    balance: int


@dataclass(frozen=True, slots=True)
class RewardUnlocked:
    account_id: UUID
    customer_id: UUID
    reward_id: UUID


@dataclass(frozen=True, slots=True)
class RewardRedeemed:
    account_id: UUID
    customer_id: UUID
    reward_id: UUID
    redemption_id: UUID
    cost: int
    balance: int


@dataclass(frozen=True, slots=True)
class PointsReversed:
    account_id: UUID
    customer_id: UUID
    source_type: str
    source_id: UUID
    units: int
    debt: int
    balance: int


@dataclass(frozen=True, slots=True)
class PointsExpired:
    account_id: UUID
    customer_id: UUID
    units: int
    balance: int


DomainEvent = StampGranted | RewardUnlocked | RewardRedeemed | PointsReversed | PointsExpired

EVENT_TYPES: dict[type[DomainEvent], str] = {
    StampGranted: "stamp.granted",
    RewardUnlocked: "reward.unlocked",
    RewardRedeemed: "reward.redeemed",
    PointsReversed: "points.reversed",
    PointsExpired: "points.expired",
}
