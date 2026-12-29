import base64
import hashlib
import hmac
import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ec import ECDSA, SECP256R1, EllipticCurvePublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from pydantic import BaseModel, Field, ValidationError
from service_kit.schemas import LINE, MAX_CENTS, Input, Moment, in_range

from payments.application.errors import InvalidSource, ProviderUnavailable
from payments.application.ports import SecretStore
from payments.domain.models import NormalizedPayment, Source

WINDOW_SECONDS = 300


def secret_name(source_id: UUID) -> str:
    return f"payment-source-{source_id}"


def check_window(raw: str) -> None:
    if not re.fullmatch(r"[0-9]{1,12}", raw):
        raise InvalidSource
    if abs(datetime.now(UTC).timestamp() - int(raw)) > WINDOW_SECONDS:
        raise InvalidSource


class NotiPagosFormat(BaseModel):
    signature_header: str
    timestamp_header: str | None = None
    signature_encoding: str = Field(default="hex", pattern="^(hex|base64)$")
    id_field: str
    amount_field: str
    amount_unit: str = Field(pattern="^(cents|soles)$")
    date_field: str
    wallet_field: str
    name_field: str | None = None
    operation_field: str | None = None


def field_of(body: Any, path: str) -> Any:
    for part in path.split("."):
        body = body[part]
    return body


def required(body: Any, path: str) -> str:
    value = field_of(body, path)
    if value is None or not str(value).strip():
        raise ValueError(path)
    return str(value).strip()


def optional(body: Any, path: str | None) -> str | None:
    value = field_of(body, path) if path else None
    return None if value is None else str(value).strip() or None


def checked_amount(cents: int) -> int:
    if not 0 < cents <= MAX_CENTS:
        raise ValueError("amount")
    return cents


def reference(raw: object) -> UUID | None:
    try:
        return UUID(str(raw))
    except ValueError:
        return None


def valid_culqi_secret(raw: str) -> bool:
    try:
        keys = json.loads(raw)
    except ValueError:
        return False
    return isinstance(keys, dict) and all(
        isinstance(keys.get(name), str) and keys[name] for name in ("user", "password", "api_key")
    )


def to_cents(value: Any, unit: str) -> int:
    text = str(value)
    if unit == "cents":
        if not re.fullmatch(r"[0-9]{1,9}", text):
            raise ValueError("amount")
        return int(text)
    match = re.fullmatch(r"([0-9]{1,7})(?:\.([0-9]{1,2}))?", text)
    if match is None:
        raise ValueError("amount")
    return int(match[1]) * 100 + int((match[2] or "0").ljust(2, "0"))


class NotiPagosSource:
    def __init__(self, secrets: SecretStore, layout: NotiPagosFormat) -> None:
        self._secrets = secrets
        self._layout = layout

    async def read(
        self, source: Source, headers: dict[str, str], raw_body: bytes
    ) -> list[NormalizedPayment]:
        layout = self._layout
        secret = await self._secrets.get(secret_name(source.id))
        if not secret:
            raise InvalidSource
        signed = raw_body
        if layout.timestamp_header:
            timestamp = headers.get(layout.timestamp_header.lower(), "")
            check_window(timestamp)
            signed = timestamp.encode() + b"." + raw_body
        digest = hmac.new(secret.encode(), signed, hashlib.sha256).digest()
        expected = (
            digest.hex()
            if layout.signature_encoding == "hex"
            else base64.b64encode(digest).decode()
        )
        received = headers.get(layout.signature_header.lower(), "").removeprefix("sha256=")
        if not hmac.compare_digest(expected.encode(), received.encode()):
            raise InvalidSource
        body = json.loads(raw_body)
        occurred_at = datetime.fromisoformat(required(body, layout.date_field))
        if occurred_at.tzinfo is None:
            raise ValueError("date")
        amount = to_cents(field_of(body, layout.amount_field), layout.amount_unit)
        name = optional(body, layout.name_field)
        operation = optional(body, layout.operation_field)
        return [
            NormalizedPayment(
                required(body, layout.id_field)[:200],
                required(body, layout.wallet_field).lower()[:40],
                checked_amount(amount),
                in_range(occurred_at),
                name[:120] if name else None,
                operation[:80] if operation else None,
            )
        ]


class CulqiSource:
    BASE_URL = "https://api.culqi.com/v2"

    def __init__(self, secrets: SecretStore, client: httpx.AsyncClient) -> None:
        self._secrets = secrets
        self._client = client

    async def read(
        self, source: Source, headers: dict[str, str], raw_body: bytes
    ) -> list[NormalizedPayment]:
        stored = json.loads(await self._secrets.get(secret_name(source.id)) or "{}")
        if not stored:
            raise InvalidSource
        credentials = f"{stored['user']}:{stored['password']}".encode()
        expected = b"Basic " + base64.b64encode(credentials)
        if not hmac.compare_digest(expected, headers.get("authorization", "").encode()):
            raise InvalidSource
        body = json.loads(raw_body)
        data = body.get("data", body)
        order_id = (json.loads(data) if isinstance(data, str) else data).get("id", "")
        if not re.fullmatch(r"ord_[A-Za-z0-9_]{5,60}", str(order_id)):
            return []
        try:
            response = await self._client.get(
                f"{self.BASE_URL}/orders/{order_id}",
                headers={"Authorization": f"Bearer {stored['api_key']}"},
                timeout=5,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ProviderUnavailable from exc
        order = response.json()
        if order.get("state") != "paid" or order.get("currency_code") != "PEN":
            return []
        paid_at = order.get("paid_at") or order.get("updated_at")
        occurred_at = datetime.fromtimestamp(int(paid_at), UTC) if paid_at else datetime.now(UTC)
        return [
            NormalizedPayment(
                str(order["id"]),
                "culqi",
                checked_amount(int(order["amount"])),
                in_range(occurred_at),
                None,
                str(order["id"]),
                reference((order.get("metadata") or {}).get("intent_id")),
            )
        ]


class DevicePayment(Input):
    external_id: str = Field(min_length=8, max_length=100, pattern=LINE)
    wallet: str = Field(pattern="^(yape|plin)$")
    amount_cents: int = Field(gt=0, le=MAX_CENTS)
    occurred_at: Moment
    payer_name: str | None = Field(default=None, max_length=120)
    operation_number: str | None = Field(default=None, max_length=40)


class DeviceBatch(Input):
    payments: list[DevicePayment] = Field(max_length=20)


def parse_device_key(pem: str) -> EllipticCurvePublicKey:
    try:
        key = load_pem_public_key(pem.encode())
    except ValueError as exc:
        raise InvalidSource from exc
    if not isinstance(key, EllipticCurvePublicKey) or not isinstance(key.curve, SECP256R1):
        raise InvalidSource
    return key


class AndroidSource:
    async def read(
        self, source: Source, headers: dict[str, str], raw_body: bytes
    ) -> list[NormalizedPayment]:
        if source.public_key is None:
            raise InvalidSource
        timestamp, nonce = headers.get("x-timestamp", ""), headers.get("x-nonce", "")
        check_window(timestamp)
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", nonce):
            raise InvalidSource
        message = f"{timestamp}\n{nonce}\n{hashlib.sha256(raw_body).hexdigest()}".encode()
        try:
            signature = base64.b64decode(headers.get("x-signature", ""), validate=True)
            parse_device_key(source.public_key).verify(signature, message, ECDSA(hashes.SHA256()))
        except (InvalidSignature, ValueError) as exc:
            raise InvalidSource from exc
        try:
            batch = DeviceBatch.model_validate_json(raw_body)
        except ValidationError as exc:
            raise ValueError("body") from exc
        return [NormalizedPayment(**item.model_dump()) for item in batch.payments]
