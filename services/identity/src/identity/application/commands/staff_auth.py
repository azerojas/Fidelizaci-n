import base64
import json
import secrets
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from identity.application.commands.challenges import decide, issue_code, payload_of, settle
from identity.application.commands.sessions import Session, start_session
from identity.application.errors import AuthenticationFailed, DeliveryFailed, InvalidInvitation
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


async def _open_business(
    store: Store, tools: Tools, data: dict[str, str], email_hmac: bytes, password: str
) -> MfaStep:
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
    await store.add_branch(Branch(uuid7(), tenant.id, "Principal", secrets.token_hex(8)))
    await store.add_staff(member, email_hmac, None, await tools.hasher.hash(password))
    await store.emit_tenant(tenant.id, TenantCreated(tenant.category))
    await store.audit(staff_id, "tenant.create", tenant.id, tenant.id)
    return await _mfa_step(store, tools, member, enroll=True)


async def _finish_signup(
    store: Store, tools: Tools, challenge_id: UUID, code: str, password: str
) -> MfaStep | None:
    challenge = await store.lock_challenge(challenge_id, Purpose.SIGNUP)
    if challenge is None:
        return None
    data = json.loads(payload_of(tools, challenge))
    check_password(password, data["email"])
    if not await settle(store, tools, challenge, code):
        return None
    email_hmac = tools.index.digest("email", data["email"])
    if await store.email_exists(email_hmac):
        return None
    return await _open_business(store, tools, data, email_hmac, password)


async def complete_signup(
    scopes: Scopes, tools: Tools, challenge_id: UUID, code: str, password: str
) -> MfaStep:
    return await decide(
        scopes,
        AuthenticationFailed,
        lambda store: _finish_signup(store, tools, challenge_id, code, password),
    )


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


async def _subject(
    store: Store, challenge_id: UUID, purpose: Purpose
) -> tuple[Challenge, Credentials] | None:
    challenge = await store.lock_challenge(challenge_id, purpose)
    if challenge is None or challenge.subject_id is None:
        return None
    found = await store.credentials(challenge.subject_id)
    return (challenge, found) if found else None


async def _check_totp(store: Store, tools: Tools, challenge_id: UUID, code: str) -> Session | None:
    match = await _subject(store, challenge_id, Purpose.MFA)
    if match is None:
        return None
    challenge, found = match
    member, sealed = found.staff, found.totp_enc
    if sealed is None:
        return None
    secret = tools.cipher.open("staff", "totp_enc", member.id, sealed)
    step = matching_step(secret, code, datetime.now(UTC), found.totp_last_step)
    if tools.skip_codes and step is None:
        step = found.totp_last_step
    if step is None or member.status is StaffStatus.DISABLED:
        await store.fail_challenge(challenge.id)
        return None
    await store.consume_challenge(challenge.id)
    await store.activate(member.id, step)
    return await start_session(store, tools, member.id, member.role, member.tenant_id)


async def verify_totp(scopes: Scopes, tools: Tools, challenge_id: UUID, code: str) -> Session:
    return await decide(
        scopes, AuthenticationFailed, lambda store: _check_totp(store, tools, challenge_id, code)
    )


async def _join_team(
    store: Store, tools: Tools, challenge_id: UUID, code: str, password: str
) -> MfaStep | None:
    match = await _subject(store, challenge_id, Purpose.STAFF_INVITE)
    if match is None:
        return None
    challenge, found = match
    member = found.staff
    if member.role is not Role.ADMIN or not member.email_enc:
        return None
    check_password(password, tools.cipher.open("staff", "email_enc", member.id, member.email_enc))
    if not await settle(store, tools, challenge, code) or member.status is not StaffStatus.PENDING:
        return None
    await store.set_secret(member.id, await tools.hasher.hash(password))
    return await _mfa_step(store, tools, member, enroll=True)


async def accept_invitation(
    scopes: Scopes, tools: Tools, challenge_id: UUID, code: str, password: str
) -> MfaStep:
    return await decide(
        scopes,
        InvalidInvitation,
        lambda store: _join_team(store, tools, challenge_id, code, password),
    )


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


async def _open_till(
    store: Store, tools: Tools, device_token: str, login_code: str, code: str, pin: str
) -> Session | None:
    match = await _cashier(store, tools, device_token, login_code)
    if match is None or match[1].staff.status is StaffStatus.DISABLED:
        return None
    device, member = match[0], match[1].staff
    if not await settle(store, tools, await store.lock_invitation(member.id), code):
        return None
    await store.set_secret(member.id, await tools.hasher.hash(pin))
    await store.set_failures(member.id, 0, None)
    await store.activate(member.id, 0)
    await store.revoke_subject(member.id)
    return await start_session(store, tools, member.id, member.role, member.tenant_id, device.id)


async def activate_cashier(
    scopes: Scopes, tools: Tools, device_token: str, login_code: str, code: str, pin: str
) -> Session:
    check_pin(pin)
    return await decide(
        scopes,
        InvalidInvitation,
        lambda store: _open_till(store, tools, device_token, login_code, code, pin),
    )


async def _check_pin(
    store: Store, tools: Tools, device_token: str, login_code: str, pin: str
) -> Session | None:
    match = await _cashier(store, tools, device_token, login_code)
    if match is None:
        return None
    device, found = match
    member, now = found.staff, datetime.now(UTC)
    locked = found.locked_until is not None and found.locked_until > now
    if member.status is not StaffStatus.ACTIVE or locked:
        return None
    if not await tools.hasher.verify(found.secret_hash, pin):
        failures = found.failures + 1
        pause = lock_after(failures)
        await store.set_failures(member.id, failures, now + pause if pause else None)
        return None
    await store.set_failures(member.id, 0, None)
    return await start_session(store, tools, member.id, member.role, member.tenant_id, device.id)


async def login_cashier(
    scopes: Scopes, tools: Tools, device_token: str, login_code: str, pin: str
) -> Session:
    return await decide(
        scopes,
        AuthenticationFailed,
        lambda store: _check_pin(store, tools, device_token, login_code, pin),
    )


async def request_password_reset(scopes: Scopes, tools: Tools, raw_email: str) -> Challenge:
    email = normalize_email(raw_email)
    async with scopes.auth() as store:
        found = await store.credentials_by_email(tools.index.digest("email", email))
        active = found is not None and found.staff.status is StaffStatus.ACTIVE
        challenge, code = await issue_code(
            store,
            tools,
            Purpose.PASSWORD_RESET,
            ttl=timedelta(minutes=15),
            payload=email,
            tenant_id=found.staff.tenant_id if found else None,
            subject_id=found.staff.id if found else None,
        )
        if not active:
            await store.consume_challenge(challenge.id)
    if active:
        with suppress(DeliveryFailed):
            await tools.sender.send_email(
                email, "Restablecer contraseña", f"Tu código es {code}. Vence en 15 minutos."
            )
    return challenge


async def _change_password(
    store: Store, tools: Tools, challenge_id: UUID, code: str, password: str
) -> bool:
    challenge = await store.lock_challenge(challenge_id, Purpose.PASSWORD_RESET)
    if challenge is None or challenge.subject_id is None:
        return False
    check_password(password, payload_of(tools, challenge))
    if not await settle(store, tools, challenge, code):
        return False
    staff_id = challenge.subject_id
    await store.set_secret(staff_id, await tools.hasher.hash(password))
    await store.revoke_subject(staff_id)
    await store.audit(staff_id, "password.reset", staff_id, challenge.tenant_id)
    return True


async def reset_password(
    scopes: Scopes, tools: Tools, challenge_id: UUID, code: str, password: str
) -> None:
    async with scopes.auth() as store:
        done = await _change_password(store, tools, challenge_id, code, password)
    if not done:
        raise AuthenticationFailed


async def create_recovery_codes(
    scopes: Scopes, tools: Tools, tenant_id: UUID, staff_id: UUID
) -> list[str]:
    codes = [secrets.token_hex(8) for _ in range(8)]
    async with scopes.auth() as store:
        await store.replace_recovery_codes(
            tenant_id, staff_id, [tools.index.digest("recovery", code) for code in codes]
        )
        await store.audit(staff_id, "recovery.create", staff_id, tenant_id)
    return codes


async def _use_recovery(
    store: Store, tools: Tools, challenge_id: UUID, code: str
) -> MfaStep | None:
    challenge = await store.lock_challenge(challenge_id, Purpose.MFA)
    if challenge is None or challenge.subject_id is None:
        return None
    found = await store.credentials(challenge.subject_id)
    digest = tools.index.digest("recovery", code)
    if (
        found is None
        or found.staff.status is not StaffStatus.ACTIVE
        or not await store.use_recovery_code(found.staff.id, digest)
    ):
        await store.fail_challenge(challenge.id)
        return None
    member = found.staff
    await store.revoke_subject(member.id)
    await store.audit(member.id, "recovery.use", member.id, member.tenant_id)
    return await _mfa_step(store, tools, member, enroll=True)


async def recover_totp(scopes: Scopes, tools: Tools, challenge_id: UUID, code: str) -> MfaStep:
    return await decide(
        scopes, AuthenticationFailed, lambda store: _use_recovery(store, tools, challenge_id, code)
    )
