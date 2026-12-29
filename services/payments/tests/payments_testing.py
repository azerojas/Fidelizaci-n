import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from payments.adapters.sources import NotiPagosFormat
from payments.config import Settings
from payments.main import create_app
from platform_testing import Database, Tenant, random_key
from pydantic import SecretStr

SECRET = "clave-compartida-de-prueba"
ORDERS: dict[str, dict[str, Any]] = {}
SAMPLE_FORMAT = NotiPagosFormat(
    signature_header="X-Signature",
    timestamp_header="X-Timestamp",
    id_field="id",
    amount_field="payment.amount",
    amount_unit="soles",
    date_field="payment.date",
    wallet_field="payment.wallet",
    name_field="payment.name",
    operation_field="payment.operation",
)


def culqi(request: httpx.Request) -> httpx.Response:
    order = ORDERS.get(request.url.path.rsplit("/", 1)[1])
    if request.headers["authorization"] != "Bearer sk_test" or order is None:
        return httpx.Response(404)
    return httpx.Response(200, json=order)


def build_app(database: Database) -> FastAPI:
    settings = Settings(
        **database.settings(),
        field_keys=SecretStr(json.dumps({"1": random_key()})),
        index_key=SecretStr(random_key()),
        notipagos_format=SAMPLE_FORMAT,
        culqi_enabled=True,
    )
    return create_app(settings, httpx.AsyncClient(transport=httpx.MockTransport(culqi)))


async def source(shop: Tenant, kind: str = "notipagos", **extra: Any) -> Any:
    secret = {
        "notipagos": SECRET,
        "culqi": json.dumps({"user": "u", "password": "p", "api_key": "sk_test"}),
        "android": None,
    }[kind]
    body = {"kind": kind, "branch_id": str(shop.branch_id), "secret": secret} | extra
    return await shop.ok("POST", "/payment-sources", "admin", body)


async def notify(
    shop: Tenant,
    source_key: str,
    amount: str = "25.00",
    name: str | None = "Juan Pérez G.",
    secret: str = SECRET,
    age: int = 0,
    **extra: Any,
) -> httpx.Response:
    payment = {
        "amount": amount,
        "date": datetime.now(UTC).isoformat(),
        "wallet": "Yape",
        "name": name or "",
        "operation": uuid7().hex,
    }
    body = {"id": uuid7().hex, "payment": payment | extra.pop("payment", {})} | extra
    raw = json.dumps(body).encode()
    stamp = str(int(datetime.now(UTC).timestamp()) - age)
    signature = hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return await shop.client.post(
        f"/v1/webhooks/notipagos/{source_key}",
        content=raw,
        headers={"X-Signature": signature, "X-Timestamp": stamp},
    )


@dataclass
class Phone:
    shop: Tenant
    private: ec.EllipticCurvePrivateKey
    device_id: str = ""

    async def pair(self, code: str) -> httpx.Response:
        pem = self.private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        response = await self.shop.client.post(
            "/v1/devices/pair", json={"code": code, "public_key": pem.decode()}
        )
        if response.is_success:
            self.device_id = response.json()["device_id"]
        return response

    def request(self, payments: list[dict[str, Any]], age: int = 0) -> dict[str, Any]:
        raw = json.dumps({"payments": payments}).encode()
        stamp, nonce = str(int(datetime.now(UTC).timestamp()) - age), secrets.token_urlsafe(16)
        message = f"{stamp}\n{nonce}\n{hashlib.sha256(raw).hexdigest()}".encode()
        signature = self.private.sign(message, ec.ECDSA(hashes.SHA256()))
        headers = {
            "X-Device-Id": self.device_id,
            "X-Timestamp": stamp,
            "X-Nonce": nonce,
            "X-Signature": base64.b64encode(signature).decode(),
        }
        return {"content": raw, "headers": headers}
