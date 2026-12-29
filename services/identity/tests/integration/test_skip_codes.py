from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid7

import pytest
from fastapi import FastAPI
from identity_testing import PASSWORD, random_phone


@pytest.fixture
def without_codes(app: FastAPI) -> Iterator[None]:
    current = app.state.services
    app.state.services = replace(current, tools=replace(current.tools, skip_codes=True))
    yield
    app.state.services = current


async def sign_in_customer(api: Any) -> Any:
    challenge = await api.ok("/auth/otp", {"phone": random_phone()})
    body = {
        "challenge_id": challenge["challenge_id"],
        "code": "000000",
        "accepted_policy_version": "2027-01",
    }
    return challenge, await api.post("/auth/otp/verify", body)


async def test_codes_are_required_by_default(api: Any, shop: Any) -> None:
    challenge, _ = await sign_in_customer(api)
    assert challenge["code_required"] is True
    step = await api.ok("/auth/login", {"email": shop.email, "password": PASSWORD})
    assert step["code_required"] is True


async def test_customer_and_owner_enter_without_codes(
    api: Any, shop: Any, without_codes: None
) -> None:
    challenge, session = await sign_in_customer(api)
    assert challenge["code_required"] is False
    assert session.status_code == 200
    for _ in range(2):
        step = await api.ok("/auth/login", {"email": shop.email, "password": PASSWORD})
        assert step["code_required"] is False
        body = {"challenge_id": step["challenge_id"], "code": "000000"}
        assert (await api.post("/auth/totp", body)).status_code == 200
        assert (await api.post("/auth/totp", body)).status_code == 401


async def test_password_and_other_codes_still_count(
    api: Any, shop: Any, without_codes: None
) -> None:
    wrong = {"email": shop.email, "password": "otra-clave-larga-99"}
    assert (await api.post("/auth/login", wrong)).status_code == 401
    challenge = await api.ok("/auth/password/forgot", {"email": shop.email})
    assert challenge["code_required"] is True
    code = api.inbox.last(shop.email)
    guess = "000000" if "000000" not in code else "111111"
    body = {"challenge_id": challenge["challenge_id"], "code": guess, "password": PASSWORD}
    assert (await api.post("/auth/password/reset", body)).status_code == 401


async def test_signup_without_codes(api: Any, without_codes: None) -> None:
    challenge = await api.ok(
        "/auth/signup",
        {
            "business_name": "Café Lima",
            "category": "cafe",
            "owner_name": "Dueño",
            "email": f"{uuid7().hex}@ejemplo.pe",
        },
    )
    body = {
        "challenge_id": challenge["challenge_id"],
        "code": "000000",
        "password": PASSWORD,
    }
    step = await api.ok("/auth/signup/complete", body)
    session = await api.post("/auth/totp", {"challenge_id": step["challenge_id"], "code": "000000"})
    assert session.status_code == 200
