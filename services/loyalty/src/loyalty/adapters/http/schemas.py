from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from loyalty.application.commands.programs import ProgramData
from loyalty.domain.entities.program import Program, ProgramStatus
from loyalty.domain.policies.earning import (
    CashbackRule,
    EarningRule,
    PointsRule,
    ProgramKind,
    StampsRule,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Token = Annotated[str, StringConstraints(min_length=20, max_length=2048)]
MAX_CENTS = 100_000_000


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class BaseRuleInput(Input):
    min_amount_cents: int = Field(default=0, ge=0, le=MAX_CENTS)
    max_earnings_per_day: int = Field(default=1, ge=1, le=50)


class StampsRuleInput(BaseRuleInput):
    kind: Literal["STAMPS"]
    stamps_per_payment: int = Field(default=1, ge=1, le=10)

    def to_domain(self) -> EarningRule:
        return StampsRule(**self.model_dump(exclude={"kind"}))


class PointsRuleInput(BaseRuleInput):
    kind: Literal["POINTS"]
    cents_per_point: int = Field(ge=1, le=MAX_CENTS)

    def to_domain(self) -> EarningRule:
        return PointsRule(**self.model_dump(exclude={"kind"}))


class CashbackRuleInput(BaseRuleInput):
    kind: Literal["CASHBACK"]
    basis_points: int = Field(ge=1, le=5_000)

    def to_domain(self) -> EarningRule:
        return CashbackRule(**self.model_dump(exclude={"kind"}))


RuleInput = Annotated[
    StampsRuleInput | PointsRuleInput | CashbackRuleInput, Field(discriminator="kind")
]


class ProgramInput(Input):
    name: Name
    rule: RuleInput
    status: ProgramStatus = ProgramStatus.ACTIVE

    def to_data(self) -> ProgramData:
        return ProgramData(self.name, self.rule.to_domain(), self.status)


class ProgramUpdate(ProgramInput):
    version: int = Field(ge=1)


class RewardInput(Input):
    name: Name
    cost: int = Field(ge=1, le=MAX_CENTS)


class ManualStampInput(Input):
    card_token: Token
    amount_cents: int | None = Field(default=None, gt=0, le=MAX_CENTS)
    reason: Reason


class RedemptionInput(Input):
    redemption_token: Token


class RedemptionTokenInput(Input):
    reward_id: UUID


class ProgramOutput(BaseModel):
    id: UUID
    name: str
    kind: ProgramKind
    rule: dict[str, Any]
    status: ProgramStatus
    version: int

    @classmethod
    def of(cls, program: Program, rule: dict[str, Any]) -> ProgramOutput:
        return cls(
            id=program.id,
            name=program.name,
            kind=program.rule.kind,
            rule=rule,
            status=program.status,
            version=program.version,
        )


class RewardOutput(Output):
    id: UUID
    program_id: UUID
    name: str
    cost: int


class StampOutput(BaseModel):
    account_id: UUID
    units: int
    balance: int


class RedemptionOutput(Output):
    id: UUID
    reward_name: str
    cost: int
    balance: int


class TokenOutput(BaseModel):
    token: str
    expires_at: datetime


class CardRewardOutput(Output):
    id: UUID
    name: str
    cost: int
    available: bool


class CardOutput(Output):
    account_id: UUID
    tenant_id: UUID
    program_name: str
    kind: ProgramKind
    balance: int
    rewards: list[CardRewardOutput]


class DebtOutput(Output):
    id: UUID
    account_id: UUID
    amount: int
    created_at: datetime


class PushMessage(BaseModel):
    data: str = Field(max_length=60_000)


class PushEnvelope(BaseModel):
    message: PushMessage


class EventResult(BaseModel):
    outcome: str
