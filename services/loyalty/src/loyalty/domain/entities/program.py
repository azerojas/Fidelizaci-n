from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from loyalty.domain.entities.design import CardDesign
from loyalty.domain.policies.earning import EarningRule


class ProgramStatus(StrEnum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"


@dataclass(frozen=True, slots=True)
class Program:
    id: UUID
    tenant_id: UUID
    name: str
    rule: EarningRule
    status: ProgramStatus
    version: int
    design: CardDesign


@dataclass(frozen=True, slots=True)
class Reward:
    id: UUID
    program_id: UUID
    name: str
    cost: int


def newly_unlocked(rewards: list[Reward], before: int, after: int) -> list[Reward]:
    return [reward for reward in rewards if before < reward.cost <= after]
