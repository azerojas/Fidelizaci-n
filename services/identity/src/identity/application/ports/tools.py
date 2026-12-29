from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


class Cipher(Protocol):
    def seal(self, table: str, column: str, row_id: UUID, plain: str) -> bytes: ...
    def open(self, table: str, column: str, row_id: UUID, sealed: bytes) -> str: ...


class Index(Protocol):
    def digest(self, purpose: str, value: str) -> bytes: ...
    def matches(self, purpose: str, value: str, expected: bytes) -> bool: ...


class SecretHasher(Protocol):
    async def hash(self, secret: str) -> str: ...
    async def verify(self, hashed: str | None, secret: str) -> bool: ...


class AccessTokens(Protocol):
    def issue(
        self,
        subject_id: UUID,
        role: str,
        tenant_id: UUID | None,
        branch_id: UUID | None,
        linked_customer_id: UUID | None,
    ) -> tuple[str, datetime]: ...
    def issue_branch(self, tenant_id: UUID, branch_id: UUID) -> str: ...


class MessageSender(Protocol):
    async def send_code(self, phone: str, code: str) -> None: ...
    async def send_email(self, address: str, subject: str, text: str) -> None: ...


class HumanCheck(Protocol):
    async def passes(self, token: str, ip: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class Tools:
    cipher: Cipher
    index: Index
    hasher: SecretHasher
    access: AccessTokens
    sender: MessageSender
    human: HumanCheck
    skip_codes: bool = False
