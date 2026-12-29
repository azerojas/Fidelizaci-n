from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from service_kit.errors import Unauthorized

KeyResolver = Callable[[str], Any]


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    CASHIER = "cashier"
    CUSTOMER = "customer"


MANAGERS = frozenset({Role.OWNER, Role.ADMIN})
STAFF = MANAGERS | {Role.CASHIER}


@dataclass(frozen=True, slots=True)
class Actor:
    id: UUID
    role: Role
    tenant_id: UUID | None = None
    branch_id: UUID | None = None
    linked_customer_id: UUID | None = None

    @property
    def tenant(self) -> UUID:
        if self.tenant_id is None:
            raise Unauthorized("Credencial sin negocio")
        return self.tenant_id


class TokenVerifier:
    def __init__(self, resolve_key: KeyResolver, algorithm: str, issuer: str, audience: str):
        self._resolve_key = resolve_key
        self._algorithm = algorithm
        self._issuer = issuer
        self._audience = audience

    def verify(self, token: str) -> dict[str, Any]:
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                self._resolve_key(token),
                algorithms=[self._algorithm],
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as exc:
            raise Unauthorized("Credencial inválida") from exc
        return claims


def static_key(public_pem: str) -> KeyResolver:
    key = load_pem_public_key(public_pem.encode())
    return lambda _: key


def jwks_key(url: str) -> KeyResolver:
    client = jwt.PyJWKClient(url, cache_keys=True, timeout=5)
    return lambda token: client.get_signing_key_from_jwt(token).key


def actor_from_claims(claims: dict[str, Any]) -> Actor:
    def optional(name: str) -> UUID | None:
        return UUID(claims[name]) if claims.get(name) else None

    try:
        actor = Actor(
            id=UUID(claims["sub"]),
            role=Role(claims["role"]),
            tenant_id=optional("tenant_id"),
            branch_id=optional("branch_id"),
            linked_customer_id=optional("linked_customer_id"),
        )
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise Unauthorized("Credencial inválida") from exc
    if (actor.role is Role.CUSTOMER) != (actor.tenant_id is None):
        raise Unauthorized("Credencial inválida")
    return actor


def bearer(header: str | None) -> str:
    scheme, _, token = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise Unauthorized("Falta la credencial")
    return token
