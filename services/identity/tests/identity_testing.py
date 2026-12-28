import base64
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import httpx
from identity.domain.policies.totp import code_for

PASSWORD = "un-perro-verde-27"
PIN = "284913"


def random_key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode()


def random_phone() -> str:
    return f"9{secrets.randbelow(10**8):08d}"


def random_ip() -> str:
    return ".".join(str(secrets.randbelow(254) + 1) for _ in range(4))


def auth(session: dict[str, Any]) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {session['access_token']}",
        "Idempotency-Key": uuid7().hex,
    }


@dataclass
class Inbox:
    messages: list[tuple[str, str]] = field(default_factory=list)

    async def send_sms(self, phone: str, text: str) -> None:
        self.messages.append((phone, text))

    async def send_email(self, address: str, subject: str, text: str) -> None:
        self.messages.append((address, text))

    def last(self, address: str) -> str:
        return next(text for to, text in reversed(self.messages) if to == address)

    def code(self, address: str) -> str:
        match = re.search(r"código (?:para crear la cuenta )?es (\d+)", self.last(address))
        assert match
        return match[1]


@dataclass
class Api:
    client: httpx.AsyncClient
    inbox: Inbox
    ip: str = field(default_factory=random_ip)

    async def post(
        self, path: str, body: Any = None, session: dict[str, Any] | None = None
    ) -> httpx.Response:
        headers = {"X-Client-IP": self.ip} | (auth(session) if session else {})
        return await self.client.post(f"/v1{path}", json=body, headers=headers)

    async def get(self, path: str, session: dict[str, Any]) -> Any:
        response = await self.client.get(f"/v1{path}", headers=auth(session))
        assert response.status_code == 200, response.text
        return response.json()

    async def ok(self, path: str, body: Any = None, session: dict[str, Any] | None = None) -> Any:
        response = await self.post(path, body, session)
        assert response.is_success, response.text
        return response.json() if response.content else None

    async def request_otp(self, phone: str) -> dict[str, Any]:
        challenge = await self.ok("/auth/otp", {"phone": phone})
        return {"challenge_id": challenge["challenge_id"], "code": self.inbox.code(f"+51{phone}")}

    async def customer(self, phone: str | None = None, branch_code: str | None = None) -> Any:
        otp = await self.request_otp(phone or random_phone())
        body = otp | {"accepted_policy_version": "2027-01", "branch_code": branch_code}
        return await self.ok("/auth/otp/verify", body)


def totp(secret: str, offset: int = 0) -> str:
    return code_for(secret, int(datetime.now(UTC).timestamp()) // 30 + offset)


@dataclass
class Business:
    api: Api
    email: str = field(default_factory=lambda: f"{uuid7().hex}@ejemplo.pe")
    secret: str = ""
    owner: dict[str, Any] = field(default_factory=dict)
    branch: dict[str, Any] = field(default_factory=dict)
    device_token: str = ""

    async def setup(self) -> Business:
        challenge = await self.api.ok(
            "/auth/signup",
            {
                "business_name": "Café Lima",
                "category": "cafe",
                "owner_name": "Dueño",
                "email": self.email,
            },
        )
        step = await self.api.ok(
            "/auth/signup/complete",
            {
                "challenge_id": challenge["challenge_id"],
                "code": self.api.inbox.code(self.email),
                "password": PASSWORD,
            },
        )
        self.secret = step["totp_secret"]
        self.owner = await self.api.ok(
            "/auth/totp", {"challenge_id": step["challenge_id"], "code": totp(self.secret, -1)}
        )
        self.branch = (await self.api.get("/branches", self.owner))[0]
        return self

    async def enroll(self, branch_id: str | None = None) -> str:
        enrollment = await self.api.ok(
            "/devices/enrollments",
            {"branch_id": branch_id or self.branch["id"], "name": "Caja 1"},
            self.owner,
        )
        device = await self.api.ok("/auth/devices", {"code": enrollment["code"]})
        return str(device["device_token"])

    async def cashier(self, phone: str | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        self.device_token = self.device_token or await self.enroll()
        member = await self.api.ok(
            "/staff",
            {
                "role": "cashier",
                "name": "Caja",
                "branch_id": self.branch["id"],
                "phone": phone or random_phone(),
            },
            self.owner,
        )
        invitation = await self.api.ok(f"/staff/{member['id']}/invitation", None, self.owner)
        session = await self.api.ok(
            "/auth/cashier/activate",
            {
                "device_token": self.device_token,
                "login_code": member["login_code"],
                "code": invitation["activation_code"],
                "pin": PIN,
            },
        )
        return member, session

    async def login_cashier(self, member: dict[str, Any], pin: str = PIN) -> httpx.Response:
        return await self.api.post(
            "/auth/cashier",
            {
                "device_token": self.device_token,
                "login_code": member["login_code"],
                "pin": pin,
            },
        )

    async def admin(self) -> dict[str, Any]:
        email = f"{uuid7().hex}@ejemplo.pe"
        member = await self.api.ok(
            "/staff", {"role": "admin", "name": "Admin", "email": email}, self.owner
        )
        invitation = await self.api.ok(f"/staff/{member['id']}/invitation", None, self.owner)
        assert invitation["activation_code"] is None
        step = await self.api.ok(
            "/auth/invitations/accept",
            {
                "challenge_id": invitation["challenge_id"],
                "code": self.api.inbox.code(email),
                "password": PASSWORD,
            },
        )
        session = await self.api.ok(
            "/auth/totp",
            {"challenge_id": step["challenge_id"], "code": totp(step["totp_secret"])},
        )
        return session | {"id": member["id"]}
