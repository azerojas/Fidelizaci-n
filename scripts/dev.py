import argparse
import base64
import hashlib
import hmac
import json
import re
import secrets
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx
import sample_data
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from identity.domain.policies.totp import code_for

ROOT = Path(__file__).parents[1]
SIGNING_KEY = ROOT / ".env.identity-key"
SERVICES = ("loyalty", "identity", "payments", "booking", "engagement")
IDENTITY = "http://127.0.0.1:8082/v1"
LOYALTY = "http://127.0.0.1:8081/v1"
PAYMENTS = "http://127.0.0.1:8083/v1"
ENGAGEMENT = "http://127.0.0.1:8085/v1"
WEBHOOK = "http://127.0.0.1:8090/v1/webhooks/notipagos"
NOTIPAGOS_TEST_FORMAT = {
    "signature_header": "X-Signature",
    "timestamp_header": "X-Timestamp",
    "id_field": "id",
    "amount_field": "payment.amount",
    "amount_unit": "soles",
    "date_field": "payment.date",
    "wallet_field": "payment.wallet",
    "name_field": "payment.name",
    "operation_field": "payment.operation",
}
RESULTS = {
    "MATCHED": "Se emparejó con un cliente y su sello llega solo.",
    "REVIEW": "Está en «Por revisar»: la caja confirma de quién es.",
    "UNMATCHED": "Está en «Sin cliente»: nadie avisó un pago de ese monto.",
}
ACCOUNT = ROOT / ".env.demo"
CASHIER_PIN = "284913"
TUNNELS = ("tunnel-customer", "tunnel-panel")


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


def read_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def update(name: str, values: dict[str, str]) -> None:
    path = ROOT / name
    path.write_text(env(read_env(path) | values), encoding="utf-8", newline="\n")


def panel_url() -> str:
    return f"http://localhost:{read_env(ROOT / '.env').get('PANEL_PORT', '3001')}"


def local_origins() -> list[str]:
    urls = ["http://localhost:3000", panel_url()]
    return urls + [url.replace("localhost", "127.0.0.1") for url in urls]


def complete(name: str, values: dict[str, str]) -> None:
    path = ROOT / name
    current = read_env(path)
    missing = {key: value for key, value in values.items() if key not in current}
    if missing:
        path.write_text(env(current | missing), encoding="utf-8", newline="\n")
    print(f"{name}: {len(missing)} valores agregados")


def public_pem(key: Ed25519PrivateKey) -> str:
    return (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )


def load_key(pem: str) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(pem.replace("\\n", "\n").encode(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise SystemExit("La clave local no es Ed25519")
    return key


def one_line(pem: str) -> str:
    return pem.replace("\n", "\\n")


def vapid_pair() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    raw = key.private_numbers().private_value.to_bytes(32)
    point = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    private, public = (base64.urlsafe_b64encode(item).decode().rstrip("=") for item in (raw, point))
    return private, public


def init() -> None:
    write_once(SIGNING_KEY, private_pem(Ed25519PrivateKey.generate()))
    signing_pem = SIGNING_KEY.read_text(encoding="utf-8")
    public = one_line(public_pem(load_key(signing_pem)))
    pubsub_file = ROOT / ".env.pubsub"
    generated = one_line(private_pem(Ed25519PrivateKey.generate()))
    complete(pubsub_file.name, {"PUBSUB_SIGNING_KEY": generated})
    pubsub_key = load_key(read_env(pubsub_file)["PUBSUB_SIGNING_KEY"])
    internal = one_line(public_pem(pubsub_key))

    def database(service: str, role: str) -> str:
        return f"postgresql+asyncpg://{service}_{role}:dev_{role}@db:5432/db_{service}"

    def common(service: str) -> dict[str, str]:
        name = service.upper()
        return {
            f"{name}_ENVIRONMENT": "local",
            f"{name}_DATABASE_URL": database(service, "app"),
            f"{name}_CUSTOMER_DATABASE_URL": database(service, "customer"),
            f"{name}_PUBLISHER_DATABASE_URL": database(service, "publisher"),
            f"{name}_PUBSUB_PROJECT": "local",
            f"{name}_PUBSUB_USE_METADATA_TOKEN": "false",
        }

    def consumer(service: str) -> dict[str, str]:
        name = service.upper()
        return common(service) | {
            f"{name}_WORKER_DATABASE_URL": database(service, "worker"),
            f"{name}_ACCESS_TOKEN_ISSUER": "identity",
            f"{name}_ACCESS_TOKEN_PUBLIC_KEY": public,
            f"{name}_INTERNAL_AUDIENCE": f"{service}-internal",
            f"{name}_INTERNAL_SERVICE_ACCOUNT": "pubsub@local",
            f"{name}_INTERNAL_PUBLIC_KEY": internal,
        }

    complete(
        ".env",
        consumer("loyalty")
        | {
            "LOYALTY_AUDITOR_DATABASE_URL": database("loyalty", "auditor"),
            "LOYALTY_NETWORK_DATABASE_URL": database("loyalty", "network"),
            "LOYALTY_NETWORK_ENABLED": "true",
            "LOYALTY_QR_PRIVATE_KEY": one_line(private_pem(Ed25519PrivateKey.generate())),
        },
    )
    complete(
        ".env.identity",
        common("identity")
        | {
            "IDENTITY_AUTH_DATABASE_URL": database("identity", "auth"),
            "IDENTITY_ACCESS_TOKEN_PRIVATE_KEY": one_line(signing_pem),
            "IDENTITY_FIELD_KEYS": f'{{"1":"{random_key()}"}}',
            "IDENTITY_INDEX_KEY": random_key(),
            "IDENTITY_MESSAGING_PROVIDER": "console",
            "IDENTITY_TRUST_CLIENT_IP_HEADER": "true",
        },
    )
    complete(
        ".env.payments",
        consumer("payments")
        | {
            "PAYMENTS_FIELD_KEYS": f'{{"1":"{random_key()}"}}',
            "PAYMENTS_INDEX_KEY": random_key(),
            "PAYMENTS_TRUST_CLIENT_IP_HEADER": "true",
            "PAYMENTS_NOTIPAGOS_FORMAT": json.dumps(NOTIPAGOS_TEST_FORMAT),
        },
    )
    complete(".env.booking", consumer("booking"))
    vapid_private, vapid_public = vapid_pair()
    complete(
        ".env.engagement",
        consumer("engagement")
        | {
            "ENGAGEMENT_VAPID_PRIVATE_KEY": vapid_private,
            "ENGAGEMENT_VAPID_CONTACT": "mailto:pruebas@ejemplo.pe",
        },
    )
    if vapid_private == read_env(ROOT / ".env.engagement")["ENGAGEMENT_VAPID_PRIVATE_KEY"]:
        complete(".env.web", {"VAPID_PUBLIC_KEY": vapid_public})
    complete(".env.web", {"CUSTOMER_URL": "http://localhost:3000", "NETWORK_ENABLED": "true"})
    complete(
        ".env.gateway",
        {
            "GATEWAY_ENVIRONMENT": "local",
            "GATEWAY_ACCESS_TOKEN_PUBLIC_KEY": public,
            "GATEWAY_ALLOWED_ORIGINS": json.dumps(local_origins()),
            "GATEWAY_USE_IAM": "false",
        },
    )


def roles() -> None:
    for service in SERVICES:
        path = f"/docker-entrypoint-initdb.d/{service}.sql"
        command = ["docker", "compose", "exec", "-T", "db", "psql", "-qU", "postgres", "-f", path]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8")  # noqa: S603
        errors = [line for line in result.stderr.splitlines() if "ERROR" in line]
        unexpected = [line for line in errors if "already exists" not in line]
        if result.returncode or unexpected:
            raise SystemExit("\n".join(unexpected) or result.stderr)
        print(f"Roles de {service} listos")


def received_code(recipient: str) -> str:
    for _ in range(20):
        logs = subprocess.run(
            ["docker", "compose", "logs", "backend", "--no-log-prefix", "--tail", "1000"],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            check=True,
        ).stdout
        found = re.findall(rf"{re.escape(recipient)}: .*? es (\d+)\.", logs)
        if found:
            return str(found[-1])
        time.sleep(0.25)
    raise SystemExit("No llegó el código a la consola del backend")


def call(
    url: str,
    body: Any = None,
    session: dict[str, Any] | None = None,
    method: str | None = None,
    address: str = "127.0.0.1",
) -> Any:
    headers = {"Idempotency-Key": uuid7().hex, "X-Client-IP": address}
    if session:
        headers["Authorization"] = f"Bearer {session['access_token']}"
    method = method or ("POST" if body is not None else "GET")
    response = httpx.request(method, url, json=body, headers=headers, timeout=10)
    if response.is_error:
        raise SystemExit(f"{url}: {response.status_code} {response.text}")
    return response.json() if response.content else None


def totp_now(secret: str) -> str:
    return code_for(secret, int(datetime.now(UTC).timestamp()) // 30)


def scenario(
    email: str, password: str, phone: str, rewards: dict[str, int], stamps: int
) -> dict[str, Any]:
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
            "password": password,
        },
    )
    secret = step["totp_secret"]
    owner = call(
        f"{IDENTITY}/auth/totp",
        {"challenge_id": step["challenge_id"], "code": totp_now(secret)},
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
            "pin": CASHIER_PIN,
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
    rule = {"kind": "STAMPS", "max_earnings_per_day": 20}
    program = call(f"{LOYALTY}/programs", {"name": "Café", "rule": rule}, owner)
    created = [
        call(
            f"{LOYALTY}/programs/{program['id']}/rewards",
            {"name": name, "cost": cost},
            owner,
        )
        for name, cost in rewards.items()
    ]
    for _ in range(stamps):
        card = call(f"{LOYALTY}/me/card-token", {}, customer)["token"]
        stamp = call(
            f"{LOYALTY}/stamps/manual",
            {"card_token": card, "reason": "Pago en efectivo"},
            cashier,
        )
        print(f"Sello sumado. Saldo: {stamp['balance']}")
    return {
        "secret": secret,
        "branch": branch,
        "cashier": cashier,
        "customer": customer,
        "login_code": member["login_code"],
        "rewards": created,
    }


def demo() -> None:
    made = scenario(
        f"{uuid7().hex[-12:]}@ejemplo.pe",
        secrets.token_urlsafe(18),
        f"9{secrets.randbelow(10**8):08d}",
        {"Café gratis": 3},
        3,
    )
    reward = {"reward_id": made["rewards"][0]["id"]}
    token = call(f"{LOYALTY}/me/redemption-tokens", reward, made["customer"])
    body = {"redemption_token": token["token"]}
    redeemed = call(f"{LOYALTY}/redemptions", body, made["cashier"])
    print(f"Canjeado: {redeemed['reward_name']}. Saldo: {redeemed['balance']}")


def account() -> None:
    if not ACCOUNT.exists():
        email = f"demo-{secrets.token_hex(3)}@ejemplo.pe"
        password = f"cafeteria-{secrets.token_hex(5)}"
        phone = f"9{secrets.randbelow(10**8):08d}"
        made = scenario(email, password, phone, {"Galleta gratis": 4, "Café gratis": 8}, 5)
        values = {
            "EMAIL": email,
            "PASSWORD": password,
            "TOTP_SECRET": made["secret"],
            "PHONE": phone,
            "CASHIER_USER": made["login_code"],
            "CASHIER_PIN": CASHIER_PIN,
            "BRANCH_CODE": made["branch"]["public_code"],
        }
        write_once(ACCOUNT, env(values))
    saved = read_env(ACCOUNT)
    print(f"Cliente  http://localhost:3000  celular {saved['PHONE']}")
    print(f"Dueño    {panel_url()}/entrar  {saved['EMAIL']}  {saved['PASSWORD']}")
    print(f"Caja     usuario {saved['CASHIER_USER']}  PIN {saved['CASHIER_PIN']}")
    print(f"QR       http://localhost:3000/n/{saved['BRANCH_CODE']}")


def compose(*arguments: str) -> str:
    command = ["docker", "compose", "--profile", "telefono", *arguments]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8")  # noqa: S603
    if result.returncode:
        raise SystemExit(result.stderr)
    return result.stdout + result.stderr


def tunnel_url(service: str) -> str:
    for _ in range(30):
        logs = compose("logs", service, "--no-log-prefix")
        found = re.findall(r"https://[a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com", logs)
        if found and "Registered tunnel connection" in logs:
            return str(found[-1])
        time.sleep(1)
    compose("rm", "--stop", "--force", *TUNNELS)
    raise SystemExit(
        "Esta red no deja abrir el túnel: bloquea la salida al puerto 7844. "
        "Usa la red de tu casa o comparte los datos del celular, y repite el comando"
    )


def set_origins(customer: str, extra: list[str]) -> None:
    origins = [*local_origins(), *extra]
    update(".env.gateway", {"GATEWAY_ALLOWED_ORIGINS": json.dumps(origins)})
    update(".env.web", {"CUSTOMER_URL": customer})


def phone_on() -> None:
    update(".env.identity", {"IDENTITY_SKIP_CODES": "false"})
    update(".env.gateway", {"GATEWAY_CLIENT_IP_HEADER": "cf-connecting-ip"})
    compose("up", "-d", "--no-deps", "--force-recreate", *TUNNELS)
    customer, panel = tunnel_url(TUNNELS[0]), tunnel_url(TUNNELS[1])
    set_origins(customer, [customer, panel])
    compose("up", "-d", "--wait", "backend", "frontend")
    print(f"Cliente  {customer}")
    print(f"Negocio  {panel}/registro")
    print("Cualquiera con estas direcciones puede abrirlas. Los códigos quedaron activados.")
    print("Para cerrarlas: uv run python scripts/dev.py telefono --apagar")


def phone_off() -> None:
    compose("rm", "--stop", "--force", *TUNNELS)
    set_origins("http://localhost:3000", [])
    compose("up", "-d", "--wait", "backend", "frontend")
    print("Direcciones públicas cerradas")


def template() -> None:
    saved = read_env(ROOT / ".env.identity")
    names = ("IDENTITY_WHATSAPP_TOKEN", "IDENTITY_WHATSAPP_ACCOUNT_ID")
    if missing := [name for name in names if not saved.get(name)]:
        raise SystemExit(f"Falta en .env.identity: {', '.join(missing)}")
    version = saved.get("IDENTITY_WHATSAPP_VERSION", "v27.0")
    response = httpx.post(
        f"https://graph.facebook.com/{version}/{saved[names[1]]}/message_templates",
        headers={"Authorization": f"Bearer {saved[names[0]]}"},
        json={
            "name": saved.get("IDENTITY_WHATSAPP_TEMPLATE", "codigo_acceso"),
            "language": saved.get("IDENTITY_WHATSAPP_LANGUAGE", "es"),
            "category": "authentication",
            "components": [
                {"type": "body", "add_security_recommendation": True},
                {"type": "footer", "code_expiration_minutes": 5},
                {"type": "buttons", "buttons": [{"type": "otp", "otp_type": "copy_code"}]},
            ],
        },
        timeout=20,
    )
    if response.is_error:
        raise SystemExit(f"Meta respondió {response.status_code}: {response.text}")
    print(f"Plantilla creada. Estado: {response.json().get('status')}")


def saved_account() -> dict[str, str]:
    saved = read_env(ACCOUNT)
    if not saved:
        raise SystemExit("Primero ejecuta: uv run python scripts/dev.py cuenta")
    return saved


def owner_session(saved: dict[str, str]) -> dict[str, Any]:
    if token := saved.get("OWNER_TOKEN"):
        session: dict[str, Any] = {"access_token": token}
        headers = {"Authorization": f"Bearer {token}"}
        if httpx.get(f"{IDENTITY}/business", headers=headers, timeout=10).is_success:
            return session
    body = {"email": saved["EMAIL"], "password": saved["PASSWORD"]}
    step = call(f"{IDENTITY}/auth/login", body)
    body = {"challenge_id": step["challenge_id"], "code": totp_now(saved["TOTP_SECRET"])}
    session = call(f"{IDENTITY}/auth/totp", body)
    saved["OWNER_TOKEN"] = session["access_token"]
    ACCOUNT.write_text(env(saved), encoding="utf-8", newline="\n")
    return session


def connect_notipagos(saved: dict[str, str]) -> dict[str, str]:
    owner = owner_session(saved)
    branch = call(f"{IDENTITY}/branches", session=owner)[0]["id"]
    sources = call(f"{PAYMENTS}/payment-sources", session=owner)
    if old := saved.get("NOTIPAGOS_ID"):
        for source in [item for item in sources if item["id"] == old]:
            call(f"{PAYMENTS}/payment-sources/{old}", session=owner, method="DELETE")
            sources.remove(source)
    secret = secrets.token_urlsafe(24)
    primary = not any(item["branch_id"] == branch and item["is_primary"] for item in sources)
    body = {"kind": "notipagos", "branch_id": branch, "secret": secret, "is_primary": primary}
    created = call(f"{PAYMENTS}/payment-sources", body, owner)
    found = {
        "NOTIPAGOS_ID": created["id"],
        "NOTIPAGOS_KEY": created["key"],
        "NOTIPAGOS_SECRET": secret,
    }
    ACCOUNT.write_text(env(saved | found), encoding="utf-8", newline="\n")
    print("NotiPagos de prueba conectado a la cuenta de demostración")
    if not primary:
        print("El local ya tiene otra vía principal: estos pagos se revisan a mano")
    return saved | found


def notify(saved: dict[str, str], amount: str, name: str) -> httpx.Response:
    payment = {
        "amount": amount,
        "date": datetime.now(UTC).isoformat(),
        "wallet": "Yape",
        "name": name,
        "operation": uuid7().hex,
    }
    raw = json.dumps({"id": uuid7().hex, "payment": payment}).encode()
    stamp = str(int(datetime.now(UTC).timestamp()))
    signed = stamp.encode() + b"." + raw
    signature = hmac.new(saved["NOTIPAGOS_SECRET"].encode(), signed, hashlib.sha256).hexdigest()
    return httpx.post(
        f"{WEBHOOK}/{saved['NOTIPAGOS_KEY']}",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Signature": signature,
            "X-Timestamp": stamp,
        },
        timeout=10,
    )


def payment(amount: str, name: str) -> None:
    if not re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,2})?", amount):
        raise SystemExit("Escribe el monto en soles, por ejemplo 12.50")
    saved = saved_account()
    if "NOTIPAGOS_KEY" not in saved:
        saved = connect_notipagos(saved)
    response = notify(saved, amount, name)
    if response.status_code == 401:
        saved = connect_notipagos(saved)
        response = notify(saved, amount, name)
    if response.is_error:
        raise SystemExit(f"payments: {response.status_code} {response.text}")
    for result in response.json()["results"]:
        print(f"Pago de S/ {amount} de {name}: {RESULTS.get(result, result)}")
    print(f"Míralo en {panel_url()}/pagos")


def customer_session(phone: str, branch_code: str) -> dict[str, Any]:
    address = f"10.0.{int(phone[-4:]) // 250}.{int(phone[-4:]) % 250 + 1}"
    step = call(f"{IDENTITY}/auth/otp", {"phone": phone}, address=address)
    code = received_code(f"+51{phone}") if step["code_required"] else "000000"
    body = {
        "challenge_id": step["challenge_id"],
        "code": code,
        "accepted_policy_version": "demo",
        "branch_code": branch_code,
    }
    session: dict[str, Any] = call(f"{IDENTITY}/auth/otp/verify", body, address=address)
    return session


def crowd(total: int) -> None:
    saved = saved_account()
    owner = owner_session(saved)
    place = call(f"{IDENTITY}/branches", session=owner)[0]
    branch, code = place["id"], place["public_code"]
    tenant = call(f"{IDENTITY}/business", session=owner)["id"]
    zone = next(
        (z for z in call(f"{ENGAGEMENT}/nearby", session=owner) if z["branch_id"] == branch), None
    )
    if zone is None:
        zone = {"latitude": -12.12186, "longitude": -77.03065}
        call(f"{ENGAGEMENT}/nearby/{branch}", zone, owner, "PUT")
        print("Tu local no tenía ubicación: quedó en el Parque Kennedy, Miraflores")
    phones = [item for item in saved.get("NEAR_PHONES", "").split(",") if item]
    while len(phones) < total:
        phones.append(f"9{secrets.randbelow(10**8):08d}")
    ACCOUNT.write_text(
        env(saved | {"NEAR_PHONES": ",".join(phones), "BRANCH_CODE": code}),
        encoding="utf-8",
        newline="\n",
    )
    people = [customer_session(phone, code) for phone in phones[:total]]
    grant = {"tenant_id": tenant, "granted": True, "policy_version": "demo"}
    for person in people:
        for purpose in ("marketing", "location"):
            call(f"{IDENTITY}/me/consents/{purpose}", grant, person, "PUT")
    for _ in range(20):
        for index, person in enumerate(people):
            latitude = zone["latitude"] + (0.0004 if index % 3 else 0.0022)
            point = {"latitude": latitude, "longitude": zone["longitude"]}
            call(f"{ENGAGEMENT}/me/location", point, person, "PUT")
        seen = next(
            z for z in call(f"{ENGAGEMENT}/nearby", session=owner) if z["branch_id"] == branch
        )
        if (seen["within_300"] or 0) >= total or (total < 3 and seen["within_300"] is None):
            break
        time.sleep(6.5)
    print(f"{total} clientes de prueba a menos de 300 metros durante 15 minutos")
    print(f"Míralos en {panel_url()}")


def fill() -> None:
    owner = owner_session(saved_account())
    tenant = call(f"{IDENTITY}/business", session=owner)["id"]
    branch = call(f"{IDENTITY}/branches", session=owner)[0]["id"]
    keys = read_env(ROOT / ".env.payments")["PAYMENTS_FIELD_KEYS"]
    sample_data.seed(UUID(tenant), UUID(branch), keys)
    print("Datos de muestra listos en la cuenta de demostración")
    print("Para quitarlos: uv run python scripts/dev.py limpiar")


def clean() -> None:
    sample_data.clean()
    print("Datos de muestra eliminados. Lo que creaste tú sigue igual")


def codes() -> None:
    saved = saved_account()
    left = 30 - int(datetime.now(UTC).timestamp()) % 30
    print(f"Dueño: {totp_now(saved['TOTP_SECRET'])} (cambia en {left} s)")
    print(f"Último SMS del cliente: {received_code('+51' + saved['PHONE'])}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name, action in {
        "init": init,
        "roles": roles,
        "demo": demo,
        "cuenta": account,
        "codigo": codes,
        "datos": fill,
        "limpiar": clean,
        "plantilla": template,
    }.items():
        commands.add_parser(name).set_defaults(run=lambda _, action=action: action())
    pago = commands.add_parser("pago")
    pago.add_argument("--monto", default="12.50")
    pago.add_argument("--nombre", default="Juan Pérez G.")
    pago.set_defaults(run=lambda given: payment(given.monto, given.nombre))
    cerca = commands.add_parser("cerca")
    cerca.add_argument("--clientes", type=int, default=5, choices=range(1, 9))
    cerca.set_defaults(run=lambda given: crowd(given.clientes))
    telefono = commands.add_parser("telefono")
    telefono.add_argument("--apagar", action="store_true")
    telefono.set_defaults(run=lambda given: phone_off() if given.apagar else phone_on())
    options = parser.parse_args()
    options.run(options)
