import asyncio
from typing import Any, Literal
from uuid import uuid7

import asyncpg
import httpx
import pytest
from fastapi import FastAPI
from identity.config import Settings
from identity_testing import PASSWORD, PIN, auth, random_phone, totp
from platform_testing import random_key
from pydantic import SecretStr, ValidationError

UNPROTECTED = """
SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace
AND NOT (relrowsecurity AND relforcerowsecurity) ORDER BY relname
"""


async def test_private_routes_reject_anonymous(app: FastAPI, client: httpx.AsyncClient) -> None:
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        if path.startswith(("/v1/auth/", "/v1/public/")):
            continue
        for method in operations:
            for name in ("branch_id", "staff_id", "device_id", "tenant_id", "customer_id"):
                path = path.replace(f"{{{name}}}", str(uuid7()))
            response = await client.request(method, path)
            assert response.status_code == 401, (method, path)
            checked += 1
    assert checked == 19


async def test_roles_are_enforced(api: Any, shop: Any) -> None:
    _, cashier = await shop.cashier()
    customer = await api.customer()
    for session in (cashier, customer):
        for path in ("/business", "/staff", "/devices", "/branches"):
            response = await api.client.get(f"/v1{path}", headers=auth(session))
            assert response.status_code == 403
    assert (await api.client.get("/v1/me", headers=auth(shop.owner))).status_code == 403


async def test_admin_cannot_manage_admins_or_owner(api: Any, shop: Any) -> None:
    admin = await shop.admin()
    body = {"role": "admin", "name": "Otro", "email": f"{uuid7().hex}@ejemplo.pe"}
    assert (await api.post("/staff", body, admin)).status_code == 403
    staff = await api.get("/staff", admin)
    owner = next(item for item in staff if item["role"] == "owner")
    assert (await api.post(f"/staff/{owner['id']}/disable", None, admin)).status_code == 403
    assert (await api.post(f"/staff/{admin['id']}/disable", None, admin)).status_code == 403


async def test_other_business_gets_not_found(api: Any, shop: Any, other_shop: Any) -> None:
    member, _ = await shop.cashier()
    device = (await api.get("/devices", shop.owner))[0]
    intruder = other_shop.owner
    branch = shop.branch["id"]
    attempts = [
        (f"/staff/{member['id']}/disable", None),
        (f"/staff/{member['id']}/invitation", None),
        (f"/devices/{device['id']}/revoke", None),
        (f"/branches/{branch}/rotate-code", None),
        ("/devices/enrollments", {"branch_id": branch, "name": "X"}),
        ("/staff", {"role": "cashier", "name": "X", "branch_id": branch, "phone": random_phone()}),
    ]
    for path, body in attempts:
        assert (await api.post(path, body, intruder)).status_code == 404, path
    assert len(await api.get("/staff", intruder)) == 1
    assert await api.get("/devices", intruder) == []
    assert (await shop.login_cashier(member)).status_code == 200


async def test_device_of_other_business_cannot_log_cashier_in(shop: Any, other_shop: Any) -> None:
    member, _ = await shop.cashier()
    shop.device_token = await other_shop.enroll()
    assert (await shop.login_cashier(member)).status_code == 401


async def test_otp_allows_five_attempts(api: Any) -> None:
    otp = await api.request_otp(random_phone())
    wrong = f"{(int(otp['code']) + 1) % 10**6:06d}"
    body = otp | {"accepted_policy_version": "1"}
    for _ in range(5):
        response = await api.post("/auth/otp/verify", body | {"code": wrong})
        assert response.status_code == 401
    assert (await api.post("/auth/otp/verify", body)).status_code == 401


async def test_otp_is_single_use_under_concurrency(api: Any) -> None:
    body = await api.request_otp(random_phone()) | {"accepted_policy_version": "1"}
    responses = await asyncio.gather(*(api.post("/auth/otp/verify", body) for _ in range(8)))
    assert [item.status_code for item in responses].count(200) == 1


async def test_expired_otp(api: Any, admin_db: asyncpg.Connection) -> None:
    otp = await api.request_otp(random_phone())
    await admin_db.execute(
        "UPDATE challenge SET expires_at = now() WHERE id = $1::text::uuid", otp["challenge_id"]
    )
    body = otp | {"accepted_policy_version": "1"}
    assert (await api.post("/auth/otp/verify", body)).status_code == 401


async def test_otp_limit_per_phone(api: Any) -> None:
    phone = random_phone()
    codes = [(await api.post("/auth/otp", {"phone": phone})).status_code for _ in range(7)]
    assert codes[:3] == [202] * 3
    assert 429 in codes


async def test_login_does_not_reveal_accounts(api: Any, shop: Any) -> None:
    known = await api.post("/auth/login", {"email": shop.email, "password": "otra-clave-larga"})
    unknown = await api.post("/auth/login", {"email": "x@ejemplo.pe", "password": PASSWORD})
    assert known.status_code == unknown.status_code == 401
    assert known.json()["detail"] == unknown.json()["detail"]


async def test_signup_does_not_reveal_accounts(api: Any, shop: Any) -> None:
    body = {"business_name": "X", "category": "otro", "owner_name": "Y", "email": shop.email}
    response = await api.post("/auth/signup", body)
    assert response.status_code == 202
    assert set(response.json()) == {"challenge_id", "expires_at", "code_required"}
    assert "Ya tienes una cuenta" in api.inbox.last(shop.email)


async def test_totp_code_cannot_be_replayed(api: Any, shop: Any) -> None:
    code = totp(shop.secret)
    statuses = []
    for _ in range(2):
        step = await api.ok("/auth/login", {"email": shop.email, "password": PASSWORD})
        body = {"challenge_id": step["challenge_id"], "code": code}
        statuses.append((await api.post("/auth/totp", body)).status_code)
    assert statuses == [200, 401]


async def test_refresh_reuse_revokes_the_family(api: Any, shop: Any) -> None:
    old = {"refresh_token": shop.owner["refresh_token"]}
    new = {"refresh_token": (await api.ok("/auth/refresh", old))["refresh_token"]}
    assert (await api.post("/auth/refresh", old)).status_code == 401
    assert (await api.post("/auth/refresh", new)).status_code == 401


async def test_logout(api: Any, shop: Any) -> None:
    body = {"refresh_token": shop.owner["refresh_token"]}
    assert (await api.post("/auth/logout", body)).status_code == 204
    assert (await api.post("/auth/refresh", body)).status_code == 401


async def test_pin_lock_holds_under_concurrency(shop: Any, admin_db: asyncpg.Connection) -> None:
    member, _ = await shop.cashier()
    await asyncio.gather(*(shop.login_cashier(member, "908172") for _ in range(10)))
    assert (await shop.login_cashier(member)).status_code == 401
    query = "SELECT failures FROM staff WHERE id = $1::text::uuid"
    assert await admin_db.fetchval(query, member["id"]) == 5
    await admin_db.execute(
        "UPDATE staff SET locked_until = now() WHERE id = $1::text::uuid", member["id"]
    )
    assert (await shop.login_cashier(member)).status_code == 200


async def test_revoked_device_and_disabled_staff(api: Any, shop: Any) -> None:
    member, session = await shop.cashier()
    refresh = {"refresh_token": session["refresh_token"]}
    device = (await api.get("/devices", shop.owner))[0]
    await api.ok(f"/devices/{device['id']}/revoke", None, shop.owner)
    assert (await api.post("/auth/refresh", refresh)).status_code == 401
    assert (await shop.login_cashier(member)).status_code == 401
    shop.device_token = await shop.enroll()
    session = (await shop.login_cashier(member)).json()
    await api.ok(f"/staff/{member['id']}/disable", None, shop.owner)
    refresh = {"refresh_token": session["refresh_token"]}
    assert (await api.post("/auth/refresh", refresh)).status_code == 401
    assert (await shop.login_cashier(member)).status_code == 401


async def test_device_code_is_single_use(api: Any, shop: Any) -> None:
    body = {"branch_id": shop.branch["id"], "name": "Caja"}
    code = (await api.ok("/devices/enrollments", body, shop.owner))["code"]
    responses = await asyncio.gather(*(api.post("/auth/devices", {"code": code}) for _ in range(4)))
    assert sorted(item.status_code for item in responses) == [201, 401, 401, 401]


async def test_weak_credentials_are_rejected(api: Any, shop: Any) -> None:
    member, _ = await shop.cashier()
    body = {
        "device_token": shop.device_token,
        "login_code": member["login_code"],
        "code": "00000000",
        "pin": "123456",
    }
    assert (await api.post("/auth/cashier/activate", body)).json()["title"] == "weak_pin"
    response = await api.post("/auth/cashier/activate", body | {"pin": PIN})
    assert response.json()["title"] == "invalid_invitation"


async def test_every_tenant_table_forces_rls(admin_db: asyncpg.Connection) -> None:
    rows = await admin_db.fetch(UNPROTECTED)
    assert [row["relname"] for row in rows] == ["alembic_version", "rate_limit"]


async def test_rls_contains_unfiltered_queries(
    database: Any, api: Any, shop: Any, other_shop: Any
) -> None:
    tenant = (await api.get("/business", shop.owner))["id"]
    connection = await database.connect("app")
    try:
        assert await connection.fetchval("SELECT count(*) FROM staff") == 0
        async with connection.transaction():
            await connection.execute("SELECT set_config('app.tenant_id', $1, true)", tenant)
            rows = await connection.fetch("SELECT tenant_id FROM staff")
            assert {str(row["tenant_id"]) for row in rows} == {tenant}
    finally:
        await connection.close()


@pytest.mark.parametrize(
    ("role", "statement"),
    [
        ("app", "SELECT secret_hash FROM staff"),
        ("app", "SELECT totp_enc FROM staff"),
        ("app", "SELECT secret_hmac FROM challenge"),
        ("app", "SELECT * FROM customer"),
        ("app", "SELECT * FROM refresh_token"),
        ("app", "DELETE FROM audit_log"),
        ("auth", "UPDATE audit_log SET action = 'x'"),
        ("auth", "DELETE FROM consent"),
        ("auth", "UPDATE staff SET role = 'owner'"),
        ("customer", "SELECT * FROM staff"),
        ("customer", "UPDATE consent SET granted = true"),
        ("publisher", "SELECT * FROM customer"),
    ],
)
async def test_database_roles_are_limited(database: Any, role: str, statement: str) -> None:
    connection = await database.connect(role)
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await connection.execute(statement)
    finally:
        await connection.close()


async def test_database_has_no_plain_personal_data(
    api: Any, shop: Any, admin_db: asyncpg.Connection
) -> None:
    phone = random_phone()
    await api.customer(phone, shop.branch["public_code"])
    await shop.cashier(phone)
    tables = await admin_db.fetch(
        "SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace"
    )
    for table in tables:
        rows = await admin_db.fetch(f"SELECT t::text AS content FROM {table['relname']} t")
        for row in rows:
            for value in (phone, shop.email):
                assert value not in row["content"], table["relname"]
                assert value.encode().hex() not in row["content"], table["relname"]


def test_production_requires_real_providers() -> None:
    url = SecretStr("postgresql+asyncpg://x")
    with pytest.raises(ValidationError, match="proveedor real"):
        Settings(
            environment="production",
            database_url=url,
            auth_database_url=url,
            customer_database_url=url,
            access_token_private_key=SecretStr("x"),
            field_keys=SecretStr("{}"),
            index_key=SecretStr(random_key()),
            messaging_provider="console",
        )


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_codes_cannot_be_skipped_outside_local(
    environment: Literal["staging", "production"],
) -> None:
    url = SecretStr("postgresql+asyncpg://x")
    with pytest.raises(ValidationError, match="solo se pueden desactivar en local"):
        Settings(
            environment=environment,
            database_url=url,
            auth_database_url=url,
            customer_database_url=url,
            access_token_private_key=SecretStr("x"),
            field_keys=SecretStr("{}"),
            index_key=SecretStr(random_key()),
            skip_codes=True,
        )


async def test_names_with_control_characters_are_rejected(api: Any, shop: Any) -> None:
    signup = {
        "business_name": "Café\x00",
        "category": "cafe",
        "owner_name": "Dueño",
        "email": f"{uuid7().hex}@ejemplo.pe",
    }
    assert (await api.post("/auth/signup", signup)).status_code == 422
    assert (await api.post("/branches", {"name": "Sur\x00"}, shop.owner)).status_code == 422
