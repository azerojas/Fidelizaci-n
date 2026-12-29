import asyncio
from typing import Any

import pytest
from fastapi import FastAPI
from identity_testing import PASSWORD, random_phone, totp
from service_kit.auth import Role, actor_from_claims


def actor(app: FastAPI, session: dict[str, Any]) -> Any:
    return actor_from_claims(app.state.services.access.verify(session["access_token"]))


async def test_owner_signup_and_login(app: FastAPI, api: Any, shop: Any) -> None:
    owner = actor(app, shop.owner)
    assert owner.role is Role.OWNER
    assert (await api.get("/business", shop.owner))["id"] == str(owner.tenant_id)
    step = await api.ok("/auth/login", {"email": shop.email.upper(), "password": PASSWORD})
    assert step["totp_secret"] is None
    session = await api.ok(
        "/auth/totp", {"challenge_id": step["challenge_id"], "code": totp(shop.secret)}
    )
    assert actor(app, session).id == owner.id


async def test_unfinished_signup_can_enroll_totp_again(api: Any) -> None:
    from identity_testing import Business

    shop = Business(api)
    signup = {
        "business_name": "X",
        "category": "otro",
        "owner_name": "Y",
        "email": shop.email,
    }
    challenge = await api.ok("/auth/signup", signup)
    body = {
        "challenge_id": challenge["challenge_id"],
        "code": api.inbox.code(shop.email),
        "password": PASSWORD,
    }
    first = await api.ok("/auth/signup/complete", body)
    second = await api.ok("/auth/login", {"email": shop.email, "password": PASSWORD})
    assert second["totp_secret"] not in (None, first["totp_secret"])
    stale = {"challenge_id": first["challenge_id"], "code": totp(first["totp_secret"])}
    assert (await api.post("/auth/totp", stale)).status_code == 401
    fresh = {"challenge_id": second["challenge_id"], "code": totp(second["totp_secret"])}
    await api.ok("/auth/totp", fresh)


async def test_customer_registers_and_returns(app: FastAPI, api: Any, shop: Any) -> None:
    phone = random_phone()
    session = await api.customer(phone, shop.branch["public_code"])
    identity = actor(app, session)
    assert identity.role is Role.CUSTOMER and identity.tenant_id is None
    again = await api.customer(f"+51{phone}"[3:], shop.branch["public_code"])
    assert actor(app, again).id == identity.id
    profile = await api.get("/me", session)
    assert profile["phone"] == f"*** *** {phone[-3:]}"
    assert [item["marketing"] for item in profile["businesses"]] == [False]


async def test_concurrent_registration_creates_one_customer(app: FastAPI, api: Any) -> None:
    phone = random_phone()
    codes = [await api.request_otp(phone) for _ in range(3)]
    sessions = await asyncio.gather(
        *(api.ok("/auth/otp/verify", c | {"accepted_policy_version": "1"}) for c in codes)
    )
    assert len({actor(app, session).id for session in sessions}) == 1


@pytest.mark.parametrize("purpose", ["marketing", "location"])
async def test_consents_are_separate(api: Any, shop: Any, other_shop: Any, purpose: str) -> None:
    session = await api.customer(branch_code=shop.branch["public_code"])
    url, tenant = f"/v1/me/consents/{purpose}", (await api.get("/me", session))["businesses"][0]
    from identity_testing import auth

    async def put(tenant_id: str, granted: bool) -> int:
        body = {"tenant_id": tenant_id, "granted": granted, "policy_version": "1"}
        return int((await api.client.put(url, json=body, headers=auth(session))).status_code)

    foreign = (await api.get("/business", other_shop.owner))["id"]
    assert await put(foreign, True) == 404
    for granted in (True, False):
        assert await put(tenant["tenant_id"], granted) == 204
        current = (await api.get("/me", session))["businesses"][0]
        assert current[purpose] is granted
        assert not current["location" if purpose == "marketing" else "marketing"]


async def test_join_second_business(api: Any, shop: Any, other_shop: Any) -> None:
    session = await api.customer(branch_code=shop.branch["public_code"])
    await api.ok("/me/businesses", {"branch_code": other_shop.branch["public_code"]}, session)
    assert len((await api.get("/me", session))["businesses"]) == 2


async def test_admin_invitation(app: FastAPI, shop: Any) -> None:
    session = await shop.admin()
    admin = actor(app, session)
    assert admin.role is Role.ADMIN
    assert admin.tenant_id == actor(app, shop.owner).tenant_id


async def test_cashier_session_has_branch_and_linked_customer(
    app: FastAPI, api: Any, shop: Any
) -> None:
    phone = random_phone()
    customer = actor(app, await api.customer(phone))
    member, session = await shop.cashier(phone)
    cashier = actor(app, session)
    assert cashier.role is Role.CASHIER
    assert str(cashier.branch_id) == shop.branch["id"]
    assert cashier.linked_customer_id == customer.id
    assert (await shop.login_cashier(member)).status_code == 200


async def test_refresh_rotates(app: FastAPI, api: Any, shop: Any) -> None:
    renewed = await api.ok("/auth/refresh", {"refresh_token": shop.owner["refresh_token"]})
    assert renewed["refresh_token"] != shop.owner["refresh_token"]
    assert renewed["refresh_expires_at"] == shop.owner["refresh_expires_at"]
    assert actor(app, renewed) == actor(app, shop.owner)


async def test_idempotent_branch_creation(api: Any, shop: Any) -> None:
    from identity_testing import auth

    headers = auth(shop.owner)
    responses = await asyncio.gather(
        *(api.client.post("/v1/branches", json={"name": "Sur"}, headers=headers) for _ in range(3))
    )
    assert len({item.json()["id"] for item in responses}) == 1
    other = await api.client.post("/v1/branches", json={"name": "Norte"}, headers=headers)
    assert other.status_code == 409


async def test_rotated_branch_code_stops_working(api: Any, shop: Any) -> None:
    old = shop.branch["public_code"]
    url = "/v1/public/branches/"
    assert (await api.client.get(url + old)).json()["business_name"] == "Café Lima"
    new = await api.ok(f"/branches/{shop.branch['id']}/rotate-code", None, shop.owner)
    assert (await api.client.get(url + old)).status_code == 404
    assert (await api.client.get(url + new["public_code"])).status_code == 200


async def test_erasure_removes_identity(app: FastAPI, api: Any, shop: Any) -> None:
    phone = random_phone()
    session = await api.customer(phone, shop.branch["public_code"])
    stranger = await api.request_otp(random_phone())
    assert (await api.post("/me/erase", stranger, session)).status_code == 401
    await api.ok("/me/erase", await api.request_otp(phone), session)
    refresh = {"refresh_token": session["refresh_token"]}
    assert (await api.post("/auth/refresh", refresh)).status_code == 401
    assert (await api.post("/me/businesses", {"branch_code": "0" * 16}, session)).is_error
    fresh = await api.customer(phone)
    assert actor(app, fresh).id != actor(app, session).id


async def test_password_reset_revokes_sessions(api: Any, shop: Any) -> None:
    challenge = await api.ok("/auth/password/forgot", {"email": shop.email})
    unknown = await api.post("/auth/password/forgot", {"email": "nadie@ejemplo.pe"})
    assert unknown.status_code == 202
    new = "otro-gato-azul-91"
    body = {
        "challenge_id": challenge["challenge_id"],
        "code": api.inbox.code(shop.email),
        "password": new,
    }
    await api.ok("/auth/password/reset", body)
    refresh = {"refresh_token": shop.owner["refresh_token"]}
    assert (await api.post("/auth/refresh", refresh)).status_code == 401
    old = {"email": shop.email, "password": PASSWORD}
    assert (await api.post("/auth/login", old)).status_code == 401
    await api.ok("/auth/login", old | {"password": new})


async def test_recovery_code_replaces_totp_once(api: Any, shop: Any) -> None:
    code = (await api.ok("/recovery-codes", None, shop.owner))["codes"][0]
    login = {"email": shop.email, "password": PASSWORD}
    step = await api.ok("/auth/login", login)
    body = {"challenge_id": step["challenge_id"], "code": code}
    fresh = await api.ok("/auth/totp/recover", body)
    assert fresh["totp_secret"] != shop.secret
    await api.ok(
        "/auth/totp", {"challenge_id": fresh["challenge_id"], "code": totp(fresh["totp_secret"])}
    )
    step = await api.ok("/auth/login", login)
    again = body | {"challenge_id": step["challenge_id"]}
    assert (await api.post("/auth/totp/recover", again)).status_code == 401


async def test_branch_token_and_whatsapp_need_membership_and_consent(
    app: FastAPI, api: Any, shop: Any, other_shop: Any
) -> None:
    from identity_testing import auth

    session = await api.customer("987650001", shop.branch["public_code"])
    tenant = (await api.get("/business", shop.owner))["id"]
    foreign = (await api.get("/business", other_shop.owner))["id"]
    branches = await api.get(f"/me/businesses/{tenant}/branches", session)
    assert branches[0]["id"] == shop.branch["id"]
    denied = await api.client.get(f"/v1/me/businesses/{foreign}/branches", headers=auth(session))
    assert denied.status_code == 404
    path = f"/customers/{actor(app, session).id}/whatsapp-link"
    message = {"message": "Hola, tenemos una promo"}
    assert (await api.post(path, message, shop.owner)).status_code == 404
    consent = {"tenant_id": tenant, "granted": True, "policy_version": "1"}
    await api.client.put("/v1/me/consents/marketing", json=consent, headers=auth(session))
    link = await api.ok(path, message, shop.owner)
    assert link["url"].startswith("https://wa.me/51987650001?text=Hola")
    assert (await api.post(path, message, other_shop.owner)).status_code == 404
