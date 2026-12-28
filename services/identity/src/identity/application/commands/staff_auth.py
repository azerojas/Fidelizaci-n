import base64
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from identity.application.commands.challenges import issue_code, payload_of, settle
from identity.application.commands.sessions import Session, start_session
from identity.application.errors import AuthenticationFailed, InvalidInvitation
from identity.application.ports.store import Scopes, Store
from identity.application.ports.tools import Tools
from identity.domain.entities.models import (
    Branch,
    Challenge,
    Credentials,
    Device,
    Purpose,
    Role,
    StaffMember,
    StaffStatus,
    Tenant,
)
from identity.domain.events import TenantCreated
from identity.domain.policies.contact import normalize_email
from identity.domain.policies.credentials import check_password, check_pin, lock_after
from identity.domain.policies.totp import matching_step, provisioning_uri

ISSUER = "Fidelizacion"


@dataclass(frozen=True, slots=True)
class MfaStep:
    challenge_id: UUID
    expires_at: datetime
    totp_secret: str | None = None
    totp_uri: str | None = None


async def _mfa_step(store: Store, tools: Tools, member: StaffMember, enroll: bool) -> MfaStep:
    challenge = Challenge(
        uuid7(),
        Purpose.MFA,
        datetime.now(UTC) + timedelta(minutes=10 if enroll else 5),
        member.tenant_id,
        member.id,
    )
    await store.cancel_challenges(member.id, Purpose.MFA)
    await store.add_challenge(challenge)
    if not enroll:
        return MfaStep(challenge.id, challenge.expires_at)
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    await store.set_totp(member.id, tools.cipher.seal("staff", "totp_enc", member.id, secret))
    return MfaStep(
        challenge.id, challenge.expires_at, secret, provisioning_uri(secret, member.name, ISSUER)
    )


async def request_signup(
    scopes: Scopes, tools: Tools, business: str, category: str, owner: str, raw_email: str
) -> Challenge:
    email = normalize_email(raw_email)
    payload = json.dumps(
        {"business": business, "category": category, "owner": owner, "email": email}
    )
    async with scopes.auth() as store:
        exists = await store.email_exists(tools.index.digest("email", email))
        challenge, code = await issue_code(
            store, tools, Purpose.SIGNUP, ttl=timedelta(minutes=15), payload=payload
        )
        if exists:
            await store.consume_challenge(challenge.id)
    if exists:
        text = "Ya tienes una cuenta con este correo. Inicia sesión para continuar."
    else:
        text = f"Tu código para crear la cuenta es {code}. Vence en 15 minutos."
    await tools.sender.send_email(email, "Tu cuenta de fidelización", text)
    return challenge


async def complete_signup(
    scopes: Scopes, tools: Tools, challenge_id: UUID, code: str, password: str
) -> MfaStep:
    step = None
    async with scopes.auth() as store:
        challenge = await store.lock_challenge(challenge_id, Purpose.SIGNUP)
        if challenge is not None:
            data = json.loads(payload_of(tools, challenge))
            check_password(password, data["email"])
            if await settle(store, tools, challenge, code):
                email_hmac = tools.index.digest("email", data["email"])
                if not await store.email_exists(email_hmac):
                    tenant = Tenant(uuid7(), data["business"], data["category"])
                    staff_id = uuid7()
                    member = StaffMember(
                        staff_id,
                        tenant.id,
                        None,
                        Role.OWNER,
                        data["owner"],
                        StaffStatus.PENDING,
                        None,
                        tools.cipher.seal("staff", "email_enc", staff_id, data["email"]),
                    )
                    await store.add_tenant(tenant)
                    await store.add_branch(
                        Branch(uuid7(), tenant.id, "Principal", secrets.token_hex(8))
                    )
                    await store.add_staff(
                        member, email_hmac, None, await tools.hasher.hash(password)
                    )
                    await store.emit_tenant(tenant.id, TenantCreated(tenant.category))
                    await store.audit(staff_id, "tenant.create", tenant.id, tenant.id)
                    step = await _mfa_step(store, tools, member, enroll=True)
    if step is None:
        raise AuthenticationFailed
    return step


async def login(scopes: Scopes, tools: Tools, raw_email: str, password: str) -> MfaStep:
    digest = tools.index.digest("email", normalize_email(raw_email))
    async with scopes.auth() as store:
        found = await store.credentials_by_email(digest)
    valid = await tools.hasher.verify(found.secret_hash if found else None, password)
    if found is None or not valid or found.staff.status is StaffStatus.DISABLED:
        raise AuthenticationFailed
    async with scopes.auth() as store:
        return await _mfa_step(
            store, tools, found.staff, enroll=found.staff.status is StaffStatus.PENDING
        )


async def verify_totp(scopes: Scopes, tools: Tools, challenge_id: UUID, code: str) -> Session:
    session = None
    async with scopes.auth() as store:
        challenge = await store.lock_challenge(challenge_id, Purpose.MFA)
        found = None
        if challenge is not None and challenge.subject_id is not None:
            found = await store.credentials(challenge.subject_id)
        if challenge is not None and found is not None and found.totp_enc is not None:
            member = found.staff
            secret = tools.cipher.open("staff", "totp_enc", member.id, found.totp_enc)
            step = matching_step(secret, code, datetime.now(UTC), found.totp_last_step)
            if step is None or member.status is StaffStatus.DISABLED:
                await store.fail_challenge(challenge.id)
            else:
                await store.consume_challenge(challenge.id)
                await store.activate(member.id, step)
                session = await start_session(
                    store, tools, member.id, member.role, member.tenant_id
                )
    if session is None:
        raise AuthenticationFailed
    return session


async def accept_invitation(
    scopes: Scopes, tools: Tools, challenge_id: UUID, code: str, password: str
) -> MfaStep:
    step = None
    async with scopes.auth() as store:
        challenge = await store.lock_challenge(challenge_id, Purpose.STAFF_INVITE)
        found = None
        if challenge is not None and challenge.subject_id is not None:
            found = await store.credentials(challenge.subject_id)
        if found is not None and found.staff.role is Role.ADMIN and found.staff.email_enc:
            member = found.staff
            check_password(
                password, tools.cipher.open("staff", "email_enc", member.id, found.staff.email_enc)
            )
            if await settle(store, tools, challenge, code) and member.status is StaffStatus.PENDING:
                await store.set_secret(member.id, await tools.hasher.hash(password))
                step = await _mfa_step(store, tools, member, enroll=True)
    if step is None:
        raise InvalidInvitation
    return step


async def enroll_device(scopes: Scopes, tools: Tools, code: str) -> tuple[Device, str]:
    async with scopes.auth() as store:
        challenge = await store.lock_enrollment(tools.index.digest("device-code", code))
        if challenge is None or challenge.tenant_id is None or challenge.subject_id is None:
            raise InvalidInvitation
        await store.consume_challenge(challenge.id)
        token = secrets.token_urlsafe(32)
        device = Device(
            uuid7(),
            challenge.tenant_id,
            challenge.subject_id,
            payload_of(tools, challenge),
            "ACTIVE",
        )
        await store.add_device(device, tools.index.digest("device", token))
        await store.audit(device.id, "device.enroll", device.id, device.tenant_id)
        return device, token


async def _cashier(
    store: Store, tools: Tools, device_token: str, login_code: str
) -> tuple[Device, Credentials] | None:
    device = await store.device_by_token(tools.index.digest("device", device_token))
    if device is None or device.status != "ACTIVE":
        return None
    found = await store.credentials_by_code(device.tenant_id, login_code)
    if found is None or found.staff.branch_id != device.branch_id:
        return None
    return device, found


async def activate_cashier(
    scopes: Scopes, tools: Tools, device_token: str, login_code: str, code: str, pin: str
) -> Session:
    check_pin(pin)
    session = None
    async with scopes.auth() as store:
        match = await _cashier(store, tools, device_token, login_code)
        if match is not None and match[1].staff.status is not StaffStatus.DISABLED:
            device, found = match
            member = found.staff
            if await settle(store, tools, await store.lock_invitation(member.id), code):
                await store.set_secret(member.id, await tools.hasher.hash(pin))
                await store.set_failures(member.id, 0, None)
                await store.activate(member.id, 0)
                await store.revoke_subject(member.id)
                session = await start_session(
                    store, tools, member.id, member.role, member.tenant_id, device.id
                )
    if session is None:
        raise InvalidInvitation
    return session


async def login_cashier(
    scopes: Scopes, tools: Tools, device_token: str, login_code: str, pin: str
) -> Session:
    session = None
    async with scopes.auth() as store:
        match = await _cashier(store, tools, device_token, login_code)
        now = datetime.now(UTC)
        if match is not None:
            device, found = match
            member = found.staff
            locked = found.locked_until is not None and found.locked_until > now
            if member.status is StaffStatus.ACTIVE and not locked:
                if await tools.hasher.verify(found.secret_hash, pin):
                    await store.set_failures(member.id, 0, None)
                    session = await start_session(
                        store, tools, member.id, member.role, member.tenant_id, device.id
                    )
                else:
                    failures = found.failures + 1
                    pause = lock_after(failures)
                    await store.set_failures(member.id, failures, now + pause if pause else None)
    if session is None:
        raise AuthenticationFailed
    return session
