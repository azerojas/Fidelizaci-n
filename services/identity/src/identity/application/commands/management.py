import base64
import secrets
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from identity.application.commands.challenges import INVITE_TTL, issue_code, numeric_code
from identity.application.errors import NotAllowed, NotFound
from identity.application.ports.store import Scopes, Store
from identity.application.ports.tools import Tools
from identity.domain.entities.models import (
    Branch,
    Challenge,
    Purpose,
    Role,
    StaffMember,
    StaffStatus,
)
from identity.domain.policies.contact import normalize_email, normalize_phone
from identity.domain.policies.roles import can_manage


async def create_branch(store: Store, tenant_id: UUID, actor_id: UUID, name: str) -> Branch:
    branch = Branch(uuid7(), tenant_id, name, secrets.token_hex(8))
    await store.add_branch(branch)
    await store.audit(actor_id, "branch.create", branch.id, tenant_id)
    return branch


async def rotate_branch_code(
    store: Store, tenant_id: UUID, actor_id: UUID, branch_id: UUID
) -> Branch:
    branch = await store.branch(tenant_id, branch_id)
    if branch is None:
        raise NotFound
    rotated = replace(branch, public_code=secrets.token_hex(8))
    await store.set_branch_code(tenant_id, branch_id, rotated.public_code)
    await store.audit(actor_id, "branch.rotate_code", branch_id, tenant_id)
    return rotated


async def create_admin(
    store: Store, tools: Tools, tenant_id: UUID, actor_id: UUID, name: str, raw_email: str
) -> StaffMember:
    email, staff_id = normalize_email(raw_email), uuid7()
    member = StaffMember(
        staff_id,
        tenant_id,
        None,
        Role.ADMIN,
        name,
        StaffStatus.PENDING,
        None,
        tools.cipher.seal("staff", "email_enc", staff_id, email),
    )
    await store.add_staff(member, tools.index.digest("email", email), None, None)
    await store.audit(actor_id, "staff.create", staff_id, tenant_id)
    return member


async def create_cashier(
    store: Store,
    tools: Tools,
    tenant_id: UUID,
    actor_id: UUID,
    name: str,
    branch_id: UUID,
    raw_phone: str,
) -> StaffMember:
    if await store.branch(tenant_id, branch_id) is None:
        raise NotFound
    taken = {member.login_code for member in await store.staff_list(tenant_id)}
    login_code = numeric_code()
    while login_code in taken:
        login_code = numeric_code()
    member = StaffMember(
        uuid7(), tenant_id, branch_id, Role.CASHIER, name, StaffStatus.PENDING, login_code, None
    )
    phone_hmac = tools.index.digest("phone", normalize_phone(raw_phone))
    await store.add_staff(member, None, phone_hmac, None)
    await store.audit(actor_id, "staff.create", member.id, tenant_id)
    return member


async def _managed(store: Store, tenant_id: UUID, actor_role: str, staff_id: UUID) -> StaffMember:
    member = await store.lock_staff(tenant_id, staff_id)
    if member is None:
        raise NotFound
    if not can_manage(actor_role, member.role):
        raise NotAllowed
    return member


async def invite_staff(
    scopes: Scopes, tools: Tools, tenant_id: UUID, actor_id: UUID, actor_role: str, staff_id: UUID
) -> tuple[Challenge, str | None]:
    async with scopes.tenant(tenant_id) as store:
        member = await _managed(store, tenant_id, actor_role, staff_id)
        if member.status is StaffStatus.DISABLED or (
            member.role is Role.ADMIN and member.status is StaffStatus.ACTIVE
        ):
            raise NotAllowed
        await store.cancel_challenges(staff_id, Purpose.STAFF_INVITE)
        challenge, code = await issue_code(
            store,
            tools,
            Purpose.STAFF_INVITE,
            ttl=INVITE_TTL,
            digits=8,
            tenant_id=tenant_id,
            subject_id=staff_id,
        )
        await store.audit(actor_id, "staff.invite", staff_id, tenant_id)
    if member.role is Role.CASHIER:
        return challenge, code
    assert member.email_enc is not None
    await tools.sender.send_email(
        tools.cipher.open("staff", "email_enc", member.id, member.email_enc),
        "Invitación al panel",
        f"Invitación {challenge.id}. Tu código es {code}. Vence en 24 horas.",
    )
    return challenge, None


async def disable_staff(
    store: Store, tenant_id: UUID, actor_id: UUID, actor_role: str, staff_id: UUID
) -> None:
    await _managed(store, tenant_id, actor_role, staff_id)
    await store.set_staff_status(tenant_id, staff_id, StaffStatus.DISABLED)
    await store.cancel_challenges(staff_id, Purpose.STAFF_INVITE)
    await store.revoke_subject(staff_id)
    await store.audit(actor_id, "staff.disable", staff_id, tenant_id)


async def create_enrollment(
    store: Store, tools: Tools, tenant_id: UUID, actor_id: UUID, branch_id: UUID, name: str
) -> tuple[str, datetime]:
    if await store.branch(tenant_id, branch_id) is None:
        raise NotFound
    code = base64.b32encode(secrets.token_bytes(10)).decode()
    challenge_id = uuid7()
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    await store.add_challenge(
        Challenge(
            challenge_id,
            Purpose.DEVICE_ENROLL,
            expires_at,
            tenant_id,
            branch_id,
            tools.index.digest("device-code", code),
            tools.cipher.seal("challenge", "payload_enc", challenge_id, name),
        )
    )
    await store.audit(actor_id, "device.invite", challenge_id, tenant_id)
    return code, expires_at


async def revoke_device(store: Store, tenant_id: UUID, actor_id: UUID, device_id: UUID) -> None:
    if not await store.revoke_device(tenant_id, device_id):
        raise NotFound
    await store.revoke_device_sessions(device_id)
    await store.audit(actor_id, "device.revoke", device_id, tenant_id)
