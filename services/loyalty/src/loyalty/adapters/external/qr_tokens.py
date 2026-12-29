from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from loyalty.application.errors import InvalidToken
from loyalty.application.ports.qr import CardToken, NetworkToken, RedemptionToken

ISSUER = "loyalty"
CARD_AUDIENCE = "loyalty-qr-card"
REDEMPTION_AUDIENCE = "loyalty-qr-redemption"
NETWORK_AUDIENCE = "loyalty-qr-network"


class SignedQrTokens:
    def __init__(
        self,
        private_pem: str,
        card_ttl: timedelta = timedelta(seconds=60),
        redemption_ttl: timedelta = timedelta(minutes=2),
    ) -> None:
        key = load_pem_private_key(private_pem.encode(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("La clave de QR debe ser Ed25519")
        self._private = key
        self._public = key.public_key()
        self._card_ttl = card_ttl
        self._redemption_ttl = redemption_ttl

    def _issue(
        self, audience: str, customer_id: UUID, ttl: timedelta, extra: dict[str, str]
    ) -> tuple[str, datetime]:
        now = datetime.now(UTC).replace(microsecond=0)
        expires_at = now + ttl
        claims = {
            "iss": ISSUER,
            "aud": audience,
            "sub": str(customer_id),
            "jti": str(uuid4()),
            "iat": now,
            "exp": expires_at,
        }
        return jwt.encode(claims | extra, self._private, algorithm="EdDSA"), expires_at

    def _read(self, audience: str, token: str) -> dict[str, Any]:
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                self._public,
                algorithms=["EdDSA"],
                audience=audience,
                issuer=ISSUER,
                options={"require": ["exp", "iat", "iss", "aud", "sub", "jti"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidToken from exc
        return claims

    def issue_card(self, customer_id: UUID) -> tuple[str, datetime]:
        return self._issue(CARD_AUDIENCE, customer_id, self._card_ttl, {})

    def issue_redemption(
        self, customer_id: UUID, tenant_id: UUID, reward_id: UUID
    ) -> tuple[str, datetime]:
        extra = {"tenant_id": str(tenant_id), "reward_id": str(reward_id)}
        return self._issue(REDEMPTION_AUDIENCE, customer_id, self._redemption_ttl, extra)

    def read_card(self, token: str) -> CardToken:
        claims = self._read(CARD_AUDIENCE, token)
        return CardToken(
            UUID(claims["jti"]), UUID(claims["sub"]), datetime.fromtimestamp(claims["exp"], UTC)
        )

    def read_redemption(self, token: str) -> RedemptionToken:
        claims = self._read(REDEMPTION_AUDIENCE, token)
        return RedemptionToken(
            UUID(claims["jti"]),
            UUID(claims["sub"]),
            UUID(claims["tenant_id"]),
            UUID(claims["reward_id"]),
            datetime.fromtimestamp(claims["exp"], UTC),
        )

    def issue_network(
        self, customer_id: UUID, agreement_id: UUID, account_id: UUID, points: int
    ) -> tuple[str, datetime]:
        extra = {
            "agreement_id": str(agreement_id),
            "account_id": str(account_id),
            "points": str(points),
        }
        return self._issue(NETWORK_AUDIENCE, customer_id, self._redemption_ttl, extra)

    def read_network(self, token: str) -> NetworkToken:
        claims = self._read(NETWORK_AUDIENCE, token)
        return NetworkToken(
            UUID(claims["jti"]),
            UUID(claims["sub"]),
            UUID(claims["agreement_id"]),
            UUID(claims["account_id"]),
            int(claims["points"]),
            datetime.fromtimestamp(claims["exp"], UTC),
        )
