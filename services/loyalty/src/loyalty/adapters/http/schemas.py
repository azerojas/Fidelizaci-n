from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Base64Bytes, BaseModel, Field, StringConstraints
from service_kit.schemas import LINE, MAX_CENTS, PARAGRAPH, Input, Name, Output, Token

from loyalty.application.commands.programs import ProgramData
from loyalty.domain.entities.design import CardColor, CardDesign, CardFinish, CardIcon, CardShape
from loyalty.domain.entities.program import Program, ProgramStatus
from loyalty.domain.policies.earning import RULES, EarningRule, ProgramKind

Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200, pattern=PARAGRAPH)
]
Phrase = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40, pattern=LINE)]


class BaseRuleInput(Input):
    min_amount_cents: int = Field(default=0, ge=0, le=MAX_CENTS)
    max_earnings_per_day: int = Field(default=1, ge=1, le=50)
    expires_after_days: int | None = Field(default=None, ge=30, le=1825)

    def to_domain(self) -> EarningRule:
        data = self.model_dump()
        return RULES[ProgramKind(data.pop("kind"))](**data)


class StampsRuleInput(BaseRuleInput):
    kind: Literal["STAMPS"]
    stamps_per_payment: int = Field(default=1, ge=1, le=10)


class PointsRuleInput(BaseRuleInput):
    kind: Literal["POINTS"]
    cents_per_point: int = Field(ge=1, le=MAX_CENTS)


class CashbackRuleInput(BaseRuleInput):
    kind: Literal["CASHBACK"]
    basis_points: int = Field(ge=1, le=5_000)


RuleInput = Annotated[
    StampsRuleInput | PointsRuleInput | CashbackRuleInput, Field(discriminator="kind")
]


class DesignInput(Input):
    shape: CardShape
    color: CardColor
    finish: CardFinish
    icon: CardIcon = CardIcon.RUBRO
    phrase: Phrase = ""

    def to_domain(self) -> CardDesign:
        return CardDesign(self.shape, self.color, self.finish, self.icon, self.phrase)


class DesignOutput(Output):
    shape: CardShape = CardShape.CHIP
    color: CardColor = CardColor.MAGENTA
    finish: CardFinish = CardFinish.HOLO
    icon: CardIcon = CardIcon.RUBRO
    phrase: str = ""


class LogoInput(Input):
    image: Base64Bytes = Field(max_length=64_000)


class LogoOutput(BaseModel):
    logo_id: UUID | None


class ProgramInput(Input):
    name: Name
    rule: RuleInput
    status: ProgramStatus = ProgramStatus.ACTIVE
    design: DesignInput | None = None

    def to_data(self) -> ProgramData:
        design = self.design.to_domain() if self.design else None
        return ProgramData(self.name, self.rule.to_domain(), self.status, design)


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
    design: DesignOutput = DesignOutput()

    @classmethod
    def of(cls, program: Program, rule: dict[str, Any]) -> ProgramOutput:
        return cls(
            id=program.id,
            name=program.name,
            kind=program.rule.kind,
            rule=rule,
            status=program.status,
            version=program.version,
            design=DesignOutput.model_validate(program.design),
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


class OpenCardInput(Input):
    branch_token: Token


class CardOutput(Output):
    account_id: UUID
    tenant_id: UUID
    program_name: str
    kind: ProgramKind
    balance: int
    rewards: list[CardRewardOutput]
    design: DesignOutput
    logo_id: UUID | None


class DebtOutput(Output):
    id: UUID
    account_id: UUID
    amount: int
    created_at: datetime
