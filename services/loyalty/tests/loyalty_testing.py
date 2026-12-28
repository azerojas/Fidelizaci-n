from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def pem_pair() -> tuple[str, str]:
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private.decode(), public.decode()


ACCESS_PRIVATE, ACCESS_PUBLIC = pem_pair()
INTERNAL_PRIVATE, INTERNAL_PUBLIC = pem_pair()
QR_PRIVATE, _ = pem_pair()


def access_token(role: str, subject: UUID, key: str = ACCESS_PRIVATE, **extra: Any) -> str:
    now = datetime.now(UTC)
    claims = {
        "iss": "identity",
        "aud": "fidelizacion",
        "sub": str(subject),
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=10),
    }
    claims |= {
        name: str(value) if isinstance(value, UUID) else value for name, value in extra.items()
    }
    return jwt.encode(claims, key, algorithm="EdDSA")
