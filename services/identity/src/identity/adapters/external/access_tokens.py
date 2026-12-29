from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_pem_private_key,
)

TTL = timedelta(minutes=10)
BRANCH_TTL = timedelta(hours=1)
BRANCH_AUDIENCE = "fidelizacion-branch"


class SignedAccessTokens:
    def __init__(self, private_pem: str, issuer: str, audience: str) -> None:
        key = load_pem_private_key(private_pem.encode(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("La clave de acceso debe ser Ed25519")
        self._key = key
        self._issuer = issuer
        self._audience = audience

    @property
    def public_pem(self) -> str:
        return (
            self._key.public_key()
            .public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
            .decode()
        )

    def issue(
        self,
        subject_id: UUID,
        role: str,
        tenant_id: UUID | None,
        branch_id: UUID | None,
        linked_customer_id: UUID | None,
    ) -> tuple[str, datetime]:
        now = datetime.now(UTC).replace(microsecond=0)
        claims: dict[str, object] = {
            "iss": self._issuer,
            "aud": self._audience,
            "sub": str(subject_id),
            "jti": str(uuid7()),
            "role": str(role),
            "iat": now,
            "exp": now + TTL,
        }
        optional = {
            "tenant_id": tenant_id,
            "branch_id": branch_id,
            "linked_customer_id": linked_customer_id,
        }
        claims |= {name: str(value) for name, value in optional.items() if value}
        return jwt.encode(claims, self._key, algorithm="EdDSA"), now + TTL

    def issue_branch(self, tenant_id: UUID, branch_id: UUID) -> str:
        now = datetime.now(UTC).replace(microsecond=0)
        claims = {
            "iss": self._issuer,
            "aud": BRANCH_AUDIENCE,
            "sub": str(branch_id),
            "tenant_id": str(tenant_id),
            "iat": now,
            "exp": now + BRANCH_TTL,
        }
        return jwt.encode(claims, self._key, algorithm="EdDSA")
