import argparse
import base64
import re
import secrets
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid7

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from identity.domain.policies.totp import code_for

ROOT = Path(__file__).parents[1]
SIGNING_KEY = ROOT / ".env.identity-key"
IDENTITY = "http://127.0.0.1:8082/v1"
LOYALTY = "http://127.0.0.1:8081/v1"


def private_pem(key: Ed25519PrivateKey) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def write_once(path: Path, content: str) -> None:
    if path.exists():
        print(f"{path.name} ya existe; no se modificó")
        return
    path.write_text(content, encoding="utf-8", newline="\n")
    print(f"Creado {path.name}")


def env(values: dict[str, str]) -> str:
    return "".join(f"{name}={value}\n" for name, value in values.items())


def random_key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode()


def init() -> None:
    write_once(SIGNING_KEY, private_pem(Ed25519PrivateKey.generate()))
    signing_pem = SIGNING_KEY.read_text(encoding="utf-8")
    signing = serialization.load_pem_private_key(signing_pem.encode(), password=None)
    public = (
        signing.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    loyalty_db = "postgresql+asyncpg://loyalty_{0}:dev_{0}@db:5432/db_loyalty"
    identity_db = "postgresql+asyncpg://identity_{0}:dev_{0}@db:5432/db_identity"
    write_once(
        ROOT / ".env",
        env(
            {
                "LOYALTY_ENVIRONMENT": "local",
                "LOYALTY_DATABASE_URL": loyalty_db.format("app"),
                "LOYALTY_CUSTOMER_DATABASE_URL": loyalty_db.format("customer"),
                "LOYALTY_AUDITOR_DATABASE_URL": loyalty_db.format("auditor"),
                "LOYALTY_ACCESS_TOKEN_ISSUER": "identity",
                "LOYALTY_ACCESS_TOKEN_PUBLIC_KEY": public.replace("\n", "\\n"),
                "LOYALTY_QR_PRIVATE_KEY": private_pem(Ed25519PrivateKey.generate()).replace(
                    "\n", "\\n"
                ),
                "LOYALTY_INTERNAL_AUDIENCE": "loyalty-internal",
                "LOYALTY_INTERNAL_SERVICE_ACCOUNT": "pubsub@local",
            }
        ),
    )
    write_once(
        ROOT / ".env.identity",
        env(
            {
                "IDENTITY_ENVIRONMENT": "local",
                "IDENTITY_DATABASE_URL": identity_db.format("app"),
                "IDENTITY_AUTH_DATABASE_URL": identity_db.format("auth"),
                "IDENTITY_CUSTOMER_DATABASE_URL": identity_db.format("customer"),
                "IDENTITY_ACCESS_TOKEN_PRIVATE_KEY": signing_pem.replace("\n", "\\n"),
                "IDENTITY_FIELD_KEYS": f'{{"1":"{random_key()}"}}',
                "IDENTITY_INDEX_KEY": random_key(),
                "IDENTITY_MESSAGING_PROVIDER": "console",
            }
        ),
    )


def received_code(recipient: str) -> str:
    for _ in range(20):
        logs = subprocess.run(
            ["docker", "compose", "logs", "identity", "--no-log-prefix", "--tail", "50"],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            check=True,
        ).stdout
        found = re.findall(rf"{re.escape(recipient)}: .*? es (\d+)\.", logs)
        if found:
            return str(found[-1])
        time.sleep(0.25)
    raise SystemExit("No llegó el código a la consola de identity")


def demo() -> None:
    with httpx.Client(timeout=10) as client:

        def call(url: str, body: Any = None, session: dict[str, Any] | None = None) -> Any:
            headers = {"Idempotency-Key": uuid7().hex}
            if session:
                headers["Authorization"] = f"Bearer {session['access_token']}"
            method = "POST" if body is not None else "GET"
            response = client.request(method, url, json=body, headers=headers)
            if response.is_error:
                raise SystemExit(f"{url}: {response.status_code} {response.text}")
            return response.json()

        email = f"{uuid7().hex[-12:]}@ejemplo.pe"
        phone = f"9{secrets.randbelow(10**8):08d}"
        signup = call(
            f"{IDENTITY}/auth/signup",
            {
                "business_name": "Cafetería Demo",
                "category": "cafe",
                "owner_name": "Dueño Demo",
                "email": email,
            },
        )
        step = call(
            f"{IDENTITY}/auth/signup/complete",
            {
                "challenge_id": signup["challenge_id"],
                "code": received_code(email),
                "password": secrets.token_urlsafe(18),
            },
        )
        now = int(datetime.now(UTC).timestamp()) // 30
        owner = call(
            f"{IDENTITY}/auth/totp",
            {"challenge_id": step["challenge_id"], "code": code_for(step["totp_secret"], now)},
        )
        print("Negocio creado y dueño autenticado con segundo factor")
        branch = call(f"{IDENTITY}/branches", session=owner)[0]
        enrollment = call(
            f"{IDENTITY}/devices/enrollments",
            {"branch_id": branch["id"], "name": "Caja 1"},
            owner,
        )
        device = call(f"{IDENTITY}/auth/devices", {"code": enrollment["code"]})
        member = call(
            f"{IDENTITY}/staff",
            {
                "role": "cashier",
                "name": "Caja",
                "branch_id": branch["id"],
                "phone": f"9{secrets.randbelow(10**8):08d}",
            },
            owner,
        )
        invitation = call(f"{IDENTITY}/staff/{member['id']}/invitation", {}, owner)
        cashier = call(
            f"{IDENTITY}/auth/cashier/activate",
            {
                "device_token": device["device_token"],
                "login_code": member["login_code"],
                "code": invitation["activation_code"],
                "pin": "284913",
            },
        )
        print("Caja autorizada y cajero activo")
        otp = call(f"{IDENTITY}/auth/otp", {"phone": phone})
        customer = call(
            f"{IDENTITY}/auth/otp/verify",
            {
                "challenge_id": otp["challenge_id"],
                "code": received_code(f"+51{phone}"),
                "accepted_policy_version": "demo",
                "branch_code": branch["public_code"],
            },
        )
        print("Cliente registrado con código SMS")
        rule = {"kind": "STAMPS", "max_earnings_per_day": 5}
        program = call(f"{LOYALTY}/programs", {"name": "Café", "rule": rule}, owner)
        reward = call(
            f"{LOYALTY}/programs/{program['id']}/rewards",
            {"name": "Café gratis", "cost": 3},
            owner,
        )
        for _ in range(3):
            card = call(f"{LOYALTY}/me/card-token", {}, customer)["token"]
            stamp = call(
                f"{LOYALTY}/stamps/manual",
                {"card_token": card, "reason": "Pago en efectivo"},
                cashier,
            )
            print(f"Sello sumado. Saldo: {stamp['balance']}")
        token = call(f"{LOYALTY}/me/redemption-tokens", {"reward_id": reward["id"]}, customer)
        redeemed = call(f"{LOYALTY}/redemptions", {"redemption_token": token["token"]}, cashier)
        print(f"Canjeado: {redeemed['reward_name']}. Saldo: {redeemed['balance']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init", "demo"])
    {"init": init, "demo": demo}[parser.parse_args().command]()
