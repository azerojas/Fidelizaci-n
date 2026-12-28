from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from identity.domain.entities.models import Role, StaffStatus

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Phone = Annotated[str, StringConstraints(min_length=9, max_length=20)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]
Password = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Digits6 = Annotated[str, StringConstraints(pattern="^[0-9]{6}$")]
Digits8 = Annotated[str, StringConstraints(pattern="^[0-9]{8}$")]
Opaque = Annotated[str, StringConstraints(min_length=20, max_length=200)]
BranchCode = Annotated[str, StringConstraints(pattern="^[0-9a-f]{16}$")]
PolicyVersion = Annotated[str, StringConstraints(pattern="^[A-Za-z0-9._-]{1,40}$")]
HumanToken = Annotated[str, StringConstraints(max_length=2048)]
Category = Literal["cafe", "restaurante", "barberia", "salon", "salud", "deporte", "tienda", "otro"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OtpInput(Input):
    phone: Phone
    human_token: HumanToken = ""


class OtpVerifyInput(Input):
    challenge_id: UUID
    code: Digits6
    accepted_policy_version: PolicyVersion
    branch_code: BranchCode | None = None


class SignupInput(Input):
    business_name: Name
    category: Category
    owner_name: Name
    email: Email
    human_token: HumanToken = ""


class SignupCompleteInput(Input):
    challenge_id: UUID
    code: Digits6
    password: Password


class LoginInput(Input):
    email: Email
    password: Password


class TotpInput(Input):
    challenge_id: UUID
    code: Digits6


class InvitationInput(Input):
    challenge_id: UUID
    code: Digits8
    password: Password


class DeviceInput(Input):
    code: Annotated[str, StringConstraints(pattern="^[A-Z2-7]{16}$")]


class CashierLoginInput(Input):
    device_token: Opaque
    login_code: Digits6
    pin: Digits6


class CashierActivateInput(CashierLoginInput):
    code: Digits8


class RefreshInput(Input):
    refresh_token: Opaque


class BranchInput(Input):
    name: Name


class AdminInput(Input):
    role: Literal["admin"]
    name: Name
    email: Email


class CashierInput(Input):
    role: Literal["cashier"]
    name: Name
    branch_id: UUID
    phone: Phone


StaffInput = Annotated[AdminInput | CashierInput, Field(discriminator="role")]


class EnrollmentInput(Input):
    branch_id: UUID
    name: Name


class JoinInput(Input):
    branch_code: BranchCode


class MarketingInput(Input):
    tenant_id: UUID
    granted: bool
    policy_version: PolicyVersion


class EraseInput(Input):
    challenge_id: UUID
    code: Digits6


class ChallengeOutput(BaseModel):
    challenge_id: UUID
    expires_at: datetime


class MfaOutput(Output):
    challenge_id: UUID
    expires_at: datetime
    totp_secret: str | None
    totp_uri: str | None


class SessionOutput(Output):
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime


class BusinessOutput(Output):
    id: UUID
    name: str
    category: str


class BranchOutput(Output):
    id: UUID
    name: str
    public_code: str


class PublicBranchOutput(BaseModel):
    business_name: str
    branch_name: str


class StaffOutput(Output):
    id: UUID
    role: Role
    name: str
    status: StaffStatus
    branch_id: UUID | None
    login_code: str | None


class StaffInvitationOutput(BaseModel):
    challenge_id: UUID
    expires_at: datetime
    activation_code: str | None


class EnrollmentOutput(BaseModel):
    code: str
    expires_at: datetime


class DeviceOutput(Output):
    id: UUID
    branch_id: UUID
    name: str
    status: str


class EnrolledDeviceOutput(BaseModel):
    device_id: UUID
    device_token: str


class CustomerBusinessOutput(Output):
    tenant_id: UUID
    name: str
    marketing: bool


class ProfileOutput(Output):
    id: UUID
    phone: str
    businesses: list[CustomerBusinessOutput]


class JoinOutput(BaseModel):
    tenant_id: UUID
