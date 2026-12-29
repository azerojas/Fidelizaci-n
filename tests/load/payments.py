import argparse
import asyncio
import base64
import hashlib
import json
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4, uuid7

import httpx
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = Path(__file__).parents[2]
KEY = (ROOT / ".env.identity-key").read_text(encoding="utf-8")
PAYMENTS, LOYALTY = "http://127.0.0.1:8083/v1", "http://127.0.0.1:8081/v1"
CUSTOMERS = 3
Client = httpx.AsyncClient


def token(audience: str = "fidelizacion", **claims: Any) -> str:
    now = int(time.time())
    base = {"iss": "identity", "aud": audience, "iat": now, "exp": now + 600, "jti": str(uuid4())}
    return jwt.encode(base | claims, KEY, algorithm="EdDSA")


class Shop:
    def __init__(self, client: Client, index: int) -> None:
        self.client = client
        self.tenant, self.branch, self.staff = uuid7(), uuid7(), uuid7()
        self.customers = [uuid7() for _ in range(CUSTOMERS)]
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.address = f"10.0.{index // 250}.{index % 250 + 1}"
        self.device = ""

    async def call(self, url: str, role: str, body: Any, method: str = "POST") -> Any:
        if role == "customer":
            claims: dict[str, Any] = {"sub": body.pop("sub"), "role": role}
        else:
            claims = {"sub": str(self.staff), "role": role, "tenant_id": str(self.tenant)}
            claims["branch_id"] = str(self.branch)
        headers = {
            "Authorization": f"Bearer {token(**claims)}",
            "Idempotency-Key": uuid4().hex,
            "X-Client-IP": self.address,
        }
        response = await self.client.request(method, url, json=body, headers=headers)
        response.raise_for_status()
        return response.json() if response.content else None

    def payment(self, customer: UUID) -> dict[str, Any]:
        return {
            "external_id": uuid4().hex,
            "wallet": "yape",
            "amount_cents": 1000,
            "occurred_at": datetime.now(UTC).isoformat(),
            "payer_name": "Cliente " + "".join(chr(97 + int(c, 16)) for c in customer.hex[-8:]),
        }

    async def report(self, customers: list[UUID]) -> list[str]:
        body = json.dumps({"payments": [self.payment(item) for item in customers]}).encode()
        stamp, nonce = str(int(time.time())), uuid4().hex
        message = f"{stamp}\n{nonce}\n{hashlib.sha256(body).hexdigest()}".encode()
        signature = self.key.sign(message, ec.ECDSA(hashes.SHA256()))
        headers = {
            "Content-Type": "application/json",
            "X-Device-Id": self.device,
            "X-Timestamp": stamp,
            "X-Nonce": nonce,
            "X-Signature": base64.b64encode(signature).decode(),
        }
        response = await self.client.post(
            f"{PAYMENTS}/devices/payments", content=body, headers=headers
        )
        response.raise_for_status()
        return list(response.json()["results"])

    async def prepare(self) -> None:
        rule = {"kind": "STAMPS", "max_earnings_per_day": 50}
        await self.call(f"{LOYALTY}/programs", "admin", {"name": "Carga", "rule": rule})
        body = {"kind": "android", "branch_id": str(self.branch), "is_primary": True}
        source = await self.call(f"{PAYMENTS}/payment-sources", "admin", body)
        public = self.key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        pair = await self.client.post(
            f"{PAYMENTS}/devices/pair",
            json={"code": source["key"], "public_key": public.decode()},
            headers={"X-Client-IP": self.address},
        )
        pair.raise_for_status()
        self.device = pair.json()["device_id"]
        settings = {"stamp_without_scan": True}
        await self.call(f"{PAYMENTS}/payment-settings", "admin", settings, "PUT")
        branch = token("fidelizacion-branch", sub=str(self.branch), tenant_id=str(self.tenant))
        for customer in self.customers:
            for attempt in range(3):
                intent = {"sub": str(customer), "branch_token": branch, "amount_cents": 1000}
                await self.call(f"{PAYMENTS}/me/payment-intents", "customer", intent)
                result = await self.report([customer])
                if attempt == 0:
                    assert result == ["REVIEW"], result
                    url = f"{PAYMENTS}/payments?status=REVIEW"
                    review = (await self.call(url, "cashier", None, "GET"))[0]
                    url = f"{PAYMENTS}/payments/{review['id']}/confirm"
                    await self.call(url, "cashier", {"customer_id": str(customer)})
                else:
                    assert result == ["MATCHED"], result

    async def balance(self) -> int:
        total = 0
        for customer in self.customers:
            cards = await self.call(
                f"{LOYALTY}/me/cards", "customer", {"sub": str(customer)}, "GET"
            )
            total += sum(card["balance"] for card in cards)
        return total


async def main(shops: int, seconds: int) -> None:
    limits = httpx.Limits(max_connections=100)
    async with httpx.AsyncClient(timeout=30, limits=limits) as client:
        stores = [Shop(client, index) for index in range(shops)]
        for start in range(0, shops, 6):
            await asyncio.gather(*(store.prepare() for store in stores[start : start + 6]))
        latencies: list[float] = []
        outcomes: list[str] = []

        async def device(store: Shop, delay: float) -> None:
            begin = time.monotonic() + delay
            for tick in range(seconds):
                await asyncio.sleep(max(0, begin + tick - time.monotonic()))
                sent = time.monotonic()
                outcomes.extend(await store.report(store.customers))
                latencies.append(time.monotonic() - sent)

        began = time.monotonic()
        await asyncio.gather(*(device(store, i / shops) for i, store in enumerate(stores)))
        elapsed = time.monotonic() - began
        expected = len(outcomes) + shops * CUSTOMERS * 3
        ended = time.monotonic()
        while (total := sum([await store.balance() for store in stores])) < expected:
            if time.monotonic() - ended > 60:
                break
            await asyncio.sleep(0.5)
        lag = time.monotonic() - ended
        ordered = statistics.quantiles(latencies, n=100)
        report = {
            "pagos": len(outcomes),
            "pagos_por_segundo": round(len(outcomes) / elapsed, 1),
            "emparejados": outcomes.count("MATCHED"),
            "p50_ms": round(ordered[49] * 1000),
            "p95_ms": round(ordered[94] * 1000),
            "p99_ms": round(ordered[98] * 1000),
            "sellos_esperados": expected,
            "sellos_registrados": total,
            "segundos_hasta_el_ultimo_sello": round(lag, 1),
        }
        print(json.dumps(report, indent=2, ensure_ascii=False))
        if total != expected or outcomes.count("MATCHED") != len(outcomes):
            raise SystemExit("La carga dejó pagos sin sello")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--shops", type=int, default=18)
    parser.add_argument("--seconds", type=int, default=45)
    options = parser.parse_args()
    asyncio.run(main(options.shops, options.seconds))
