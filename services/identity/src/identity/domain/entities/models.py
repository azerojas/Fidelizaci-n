from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    CASHIER = "cashier"
    CUSTOMER = "customer"


class StaffStatus(StrEnum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class Purpose(StrEnum):
    CUSTOMER_OTP = "CUSTOMER_OTP"
    SIGNUP = "SIGNUP"
    STAFF_INVITE = "STAFF_INVITE"
    MFA = "MFA"
    DEVICE_ENROLL = "DEVICE_ENROLL"
    PASSWORD_RESET = "PASSWORD_RESET"


@dataclass(frozen=True, slots=True)
class Tenant:
    id: UUID
    name: str
    category: str


@dataclass(frozen=True, slots=True)
class Branch:
    id: UUID
    tenant_id: UUID
    name: str
    public_code: str


@dataclass(frozen=True, slots=True)
class StaffMember:
    id: UUID
    tenant_id: UUID
    branch_id: UUID | None
    role: Role
    name: str
    status: StaffStatus
    login_code: str | None
    email_enc: bytes | None


@dataclass(frozen=True, slots=True)
class Credentials:
    staff: StaffMember
    phone_hmac: bytes | None
    secret_hash: str | None
    totp_enc: bytes | None
    totp_last_step: int
    failures: int
    locked_until: datetime | None


@dataclass(frozen=True, slots=True)
class Device:
    id: UUID
    tenant_id: UUID
    branch_id: UUID
    name: str
    status: str


@dataclass(frozen=True, slots=True)
class Customer:
    id: UUID
    phone_enc: bytes


@dataclass(frozen=True, slots=True)
class Challenge:
    id: UUID
    purpose: Purpose
    expires_at: datetime
    tenant_id: UUID | None = None
    subject_id: UUID | None = None
    secret_hmac: bytes | None = None
    payload_enc: bytes | None = None


@dataclass(frozen=True, slots=True)
class Family:
    id: UUID
    subject_id: UUID
    role: Role
    expires_at: datetime
    tenant_id: UUID | None = None
    device_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Consent:
    customer_id: UUID
    purpose: str
    granted: bool
    policy_version: str
    channel: str
    tenant_id: UUID | None = None
