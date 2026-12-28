import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from service_kit.context import current_correlation_id
from service_kit.db import scoped_transaction
from service_kit.events import EventEnvelope
from service_kit.idempotency import begin_idempotent, finish_idempotent
from service_kit.messaging import append_outbox
from sqlalchemy import CursorResult, Row, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from identity.application.errors import EmailUnavailable
from identity.application.ports.store import Scopes, Store
from identity.domain.entities.models import (
    Branch,
    Challenge,
    Consent,
    Credentials,
    Customer,
    Device,
    Family,
    Purpose,
    Role,
    StaffMember,
    StaffStatus,
    Tenant,
)
from identity.domain.events import EVENT_TYPES, DomainEvent

TOPIC = "identity-events"
STAFF = "SELECT id, tenant_id, branch_id, role, name, status, login_code, email_enc FROM staff"
CREDENTIALS = (
    "SELECT id, tenant_id, branch_id, role, name, status, login_code, email_enc, phone_hmac,"
    " secret_hash, totp_enc, totp_last_step, failures, locked_until FROM staff"
)
BRANCH = "SELECT id, tenant_id, name, public_code FROM branch"
DEVICE = "SELECT id, tenant_id, branch_id, name, status FROM device"
CHALLENGE = (
    "SELECT id, purpose, expires_at, tenant_id, subject_id, secret_hmac, payload_enc"
    " FROM challenge WHERE consumed_at IS NULL AND expires_at > now() AND attempts < 5"
)


def _staff(row: Row[Any]) -> StaffMember:
    return StaffMember(
        row.id,
        row.tenant_id,
        row.branch_id,
        Role(row.role),
        row.name,
        StaffStatus(row.status),
        row.login_code,
        row.email_enc,
    )


class SqlStore:
    def __init__(self, connection: AsyncConnection) -> None:
        self._connection = connection

    async def _run(self, sql: str, **params: Any) -> CursorResult[Any]:
        return await self._connection.execute(text(sql), params)

    async def add_challenge(self, challenge: Challenge) -> None:
        await self._run(
            "INSERT INTO challenge (id, purpose, expires_at, tenant_id, subject_id, secret_hmac,"
            " payload_enc) VALUES (:id, :purpose, :expires_at, :tenant_id, :subject_id,"
            " :secret_hmac, :payload_enc)",
            **asdict(challenge),
        )

    async def _challenge(self, condition: str, **params: Any) -> Challenge | None:
        row = (await self._run(f"{CHALLENGE} AND {condition} FOR UPDATE", **params)).first()
        if row is None:
            return None
        return Challenge(
            row.id,
            Purpose(row.purpose),
            row.expires_at,
            row.tenant_id,
            row.subject_id,
            row.secret_hmac,
            row.payload_enc,
        )

    async def lock_challenge(self, challenge_id: UUID, purpose: Purpose) -> Challenge | None:
        return await self._challenge(
            "id = :id AND purpose = :purpose", id=challenge_id, purpose=purpose
        )

    async def lock_enrollment(self, secret_hmac: bytes) -> Challenge | None:
        return await self._challenge(
            "purpose = 'DEVICE_ENROLL' AND secret_hmac = :secret", secret=secret_hmac
        )

    async def lock_invitation(self, staff_id: UUID) -> Challenge | None:
        return await self._challenge(
            "purpose = 'STAFF_INVITE' AND subject_id = :subject", subject=staff_id
        )

    async def fail_challenge(self, challenge_id: UUID) -> None:
        await self._run(
            "UPDATE challenge SET attempts = attempts + 1 WHERE id = :id", id=challenge_id
        )

    async def consume_challenge(self, challenge_id: UUID) -> None:
        await self._run("UPDATE challenge SET consumed_at = now() WHERE id = :id", id=challenge_id)

    async def cancel_challenges(self, subject_id: UUID, purpose: Purpose) -> None:
        await self._run(
            "UPDATE challenge SET consumed_at = now() WHERE subject_id = :subject"
            " AND purpose = :purpose AND consumed_at IS NULL",
            subject=subject_id,
            purpose=purpose,
        )

    async def add_tenant(self, tenant: Tenant) -> None:
        await self._run(
            "INSERT INTO tenant (id, name, category) VALUES (:id, :name, :category)",
            **asdict(tenant),
        )

    async def tenant(self, tenant_id: UUID) -> Tenant | None:
        row = (
            await self._run("SELECT id, name, category FROM tenant WHERE id = :id", id=tenant_id)
        ).first()
        return Tenant(**row._mapping) if row else None

    async def add_branch(self, branch: Branch) -> None:
        await self._run(
            "INSERT INTO branch (id, tenant_id, name, public_code)"
            " VALUES (:id, :tenant_id, :name, :public_code)",
            **asdict(branch),
        )

    async def branches(self, tenant_id: UUID) -> list[Branch]:
        rows = await self._run(
            f"{BRANCH} WHERE tenant_id = :tenant ORDER BY id LIMIT 200", tenant=tenant_id
        )
        return [Branch(**row._mapping) for row in rows]

    async def branch(self, tenant_id: UUID, branch_id: UUID) -> Branch | None:
        row = (
            await self._run(
                f"{BRANCH} WHERE tenant_id = :tenant AND id = :id", tenant=tenant_id, id=branch_id
            )
        ).first()
        return Branch(**row._mapping) if row else None

    async def branch_by_code(self, code: str) -> Branch | None:
        row = (await self._run(f"{BRANCH} WHERE public_code = :code", code=code)).first()
        return Branch(**row._mapping) if row else None

    async def set_branch_code(self, tenant_id: UUID, branch_id: UUID, code: str) -> None:
        await self._run(
            "UPDATE branch SET public_code = :code WHERE tenant_id = :tenant AND id = :id",
            code=code,
            tenant=tenant_id,
            id=branch_id,
        )

    async def add_staff(
        self,
        member: StaffMember,
        email_hmac: bytes | None,
        phone_hmac: bytes | None,
        secret_hash: str | None,
    ) -> None:
        try:
            await self._run(
                "INSERT INTO staff (id, tenant_id, branch_id, role, name, status, login_code,"
                " email_enc, email_hmac, phone_hmac, secret_hash) VALUES (:id, :tenant_id,"
                " :branch_id, :role, :name, :status, :login_code, :email_enc, :email_hmac,"
                " :phone_hmac, :secret_hash)",
                **asdict(member),
                email_hmac=email_hmac,
                phone_hmac=phone_hmac,
                secret_hash=secret_hash,
            )
        except IntegrityError as exc:
            if "staff_email_hmac_key" in str(exc.orig):
                raise EmailUnavailable from exc
            raise

    async def staff_list(self, tenant_id: UUID) -> list[StaffMember]:
        rows = await self._run(
            f"{STAFF} WHERE tenant_id = :tenant ORDER BY id LIMIT 1000", tenant=tenant_id
        )
        return [_staff(row) for row in rows]

    async def lock_staff(self, tenant_id: UUID, staff_id: UUID) -> StaffMember | None:
        row = (
            await self._run(
                f"{STAFF} WHERE tenant_id = :tenant AND id = :id FOR UPDATE",
                tenant=tenant_id,
                id=staff_id,
            )
        ).first()
        return _staff(row) if row else None

    async def set_staff_status(self, tenant_id: UUID, staff_id: UUID, status: str) -> None:
        await self._run(
            "UPDATE staff SET status = :status WHERE tenant_id = :tenant AND id = :id",
            status=status,
            tenant=tenant_id,
            id=staff_id,
        )

    async def email_exists(self, email_hmac: bytes) -> bool:
        found = await self._run("SELECT 1 FROM staff WHERE email_hmac = :email", email=email_hmac)
        return found.first() is not None

    async def _credentials(self, condition: str, **params: Any) -> Credentials | None:
        row = (await self._run(f"{CREDENTIALS} WHERE {condition} FOR UPDATE", **params)).first()
        if row is None:
            return None
        return Credentials(
            _staff(row),
            row.phone_hmac,
            row.secret_hash,
            row.totp_enc,
            row.totp_last_step,
            row.failures,
            row.locked_until,
        )

    async def credentials(self, staff_id: UUID) -> Credentials | None:
        return await self._credentials("id = :id", id=staff_id)

    async def credentials_by_email(self, email_hmac: bytes) -> Credentials | None:
        return await self._credentials("email_hmac = :email", email=email_hmac)

    async def credentials_by_code(self, tenant_id: UUID, code: str) -> Credentials | None:
        return await self._credentials(
            "tenant_id = :tenant AND login_code = :code", tenant=tenant_id, code=code
        )

    async def set_secret(self, staff_id: UUID, secret_hash: str) -> None:
        await self._run(
            "UPDATE staff SET secret_hash = :secret WHERE id = :id", secret=secret_hash, id=staff_id
        )

    async def set_totp(self, staff_id: UUID, totp_enc: bytes) -> None:
        await self._run(
            "UPDATE staff SET totp_enc = :totp, totp_last_step = 0 WHERE id = :id",
            totp=totp_enc,
            id=staff_id,
        )

    async def activate(self, staff_id: UUID, totp_step: int) -> None:
        await self._run(
            "UPDATE staff SET status = 'ACTIVE', totp_last_step = :step WHERE id = :id",
            step=totp_step,
            id=staff_id,
        )

    async def set_failures(
        self, staff_id: UUID, failures: int, locked_until: datetime | None
    ) -> None:
        await self._run(
            "UPDATE staff SET failures = :failures, locked_until = :until WHERE id = :id",
            failures=failures,
            until=locked_until,
            id=staff_id,
        )

    async def add_device(self, device: Device, token_hmac: bytes) -> None:
        await self._run(
            "INSERT INTO device (id, tenant_id, branch_id, name, status, token_hmac)"
            " VALUES (:id, :tenant_id, :branch_id, :name, :status, :token)",
            **asdict(device),
            token=token_hmac,
        )

    async def devices(self, tenant_id: UUID) -> list[Device]:
        rows = await self._run(
            f"{DEVICE} WHERE tenant_id = :tenant ORDER BY id DESC LIMIT 200", tenant=tenant_id
        )
        return [Device(**row._mapping) for row in rows]

    async def device(self, device_id: UUID) -> Device | None:
        row = (await self._run(f"{DEVICE} WHERE id = :id", id=device_id)).first()
        return Device(**row._mapping) if row else None

    async def device_by_token(self, token_hmac: bytes) -> Device | None:
        row = (await self._run(f"{DEVICE} WHERE token_hmac = :token", token=token_hmac)).first()
        return Device(**row._mapping) if row else None

    async def revoke_device(self, tenant_id: UUID, device_id: UUID) -> bool:
        result = await self._run(
            "UPDATE device SET status = 'REVOKED' WHERE tenant_id = :tenant AND id = :id",
            tenant=tenant_id,
            id=device_id,
        )
        return result.rowcount == 1

    async def open_customer(self, customer_id: UUID, enc: bytes, phone_hmac: bytes) -> Customer:
        await self._run(
            "INSERT INTO customer (id, phone_enc, phone_hmac, status)"
            " VALUES (:id, :enc, :phone, 'ACTIVE') ON CONFLICT (phone_hmac) DO NOTHING",
            id=customer_id,
            enc=enc,
            phone=phone_hmac,
        )
        row = (
            await self._run(
                "SELECT id, phone_enc FROM customer WHERE phone_hmac = :phone FOR UPDATE",
                phone=phone_hmac,
            )
        ).one()
        return Customer(row.id, row.phone_enc)

    async def customer(self, customer_id: UUID) -> Customer | None:
        row = (
            await self._run(
                "SELECT id, phone_enc FROM customer WHERE id = :id AND status = 'ACTIVE'",
                id=customer_id,
            )
        ).first()
        return Customer(row.id, row.phone_enc) if row else None

    async def customer_by_phone(self, phone_hmac: bytes) -> UUID | None:
        row = (
            await self._run("SELECT id FROM customer WHERE phone_hmac = :phone", phone=phone_hmac)
        ).first()
        return row.id if row else None

    async def lock_customer(self, customer_id: UUID) -> None:
        await self._run("SELECT id FROM customer WHERE id = :id FOR UPDATE", id=customer_id)

    async def erase_customer(self, customer_id: UUID) -> bool:
        result = await self._run(
            "UPDATE customer SET status = 'ERASED', phone_enc = NULL, phone_hmac = NULL"
            " WHERE id = :id AND status = 'ACTIVE'",
            id=customer_id,
        )
        return result.rowcount == 1

    async def join_tenant(self, tenant_id: UUID, customer_id: UUID, branch_id: UUID) -> bool:
        result = await self._run(
            "INSERT INTO tenant_customer (tenant_id, customer_id, branch_id)"
            " VALUES (:tenant, :customer, :branch) ON CONFLICT DO NOTHING",
            tenant=tenant_id,
            customer=customer_id,
            branch=branch_id,
        )
        return result.rowcount == 1

    async def customer_tenants(self, customer_id: UUID) -> list[Tenant]:
        rows = await self._run(
            "SELECT t.id, t.name, t.category FROM tenant t JOIN tenant_customer c"
            " ON c.tenant_id = t.id WHERE c.customer_id = :id ORDER BY c.created_at, t.id",
            id=customer_id,
        )
        return [Tenant(**row._mapping) for row in rows]

    async def latest_consent(
        self, customer_id: UUID, purpose: str, tenant_id: UUID | None
    ) -> Consent | None:
        row = (
            await self._run(
                "SELECT customer_id, purpose, granted, policy_version, channel, tenant_id"
                " FROM consent WHERE customer_id = :customer AND purpose = :purpose"
                " AND tenant_id IS NOT DISTINCT FROM CAST(:tenant AS uuid)"
                " ORDER BY created_at DESC, id DESC LIMIT 1",
                customer=customer_id,
                purpose=purpose,
                tenant=tenant_id,
            )
        ).first()
        return Consent(**row._mapping) if row else None

    async def add_consent(self, consent: Consent) -> None:
        await self._run(
            "INSERT INTO consent (id, tenant_id, customer_id, purpose, granted, policy_version,"
            " channel, correlation_id) VALUES (:id, :tenant_id, :customer_id, :purpose, :granted,"
            " :policy_version, :channel, :correlation_id)",
            id=uuid7(),
            correlation_id=current_correlation_id(),
            **asdict(consent),
        )

    async def add_family(self, family: Family) -> None:
        await self._run(
            "INSERT INTO refresh_family (id, subject_id, role, expires_at, tenant_id, device_id)"
            " VALUES (:id, :subject_id, :role, :expires_at, :tenant_id, :device_id)",
            **asdict(family),
        )

    async def add_refresh(self, token_hmac: bytes, family_id: UUID) -> None:
        await self._run(
            "INSERT INTO refresh_token (token_hmac, family_id) VALUES (:token, :family)",
            token=token_hmac,
            family=family_id,
        )

    async def lock_refresh(self, token_hmac: bytes) -> tuple[Family, bool] | None:
        row = (
            await self._run(
                "SELECT f.id, f.subject_id, f.role, f.expires_at, f.tenant_id, f.device_id,"
                " t.used_at FROM refresh_token t JOIN refresh_family f ON f.id = t.family_id"
                " WHERE t.token_hmac = :token AND f.revoked_at IS NULL AND f.expires_at > now()"
                " FOR UPDATE",
                token=token_hmac,
            )
        ).first()
        if row is None:
            return None
        family = Family(
            row.id, row.subject_id, Role(row.role), row.expires_at, row.tenant_id, row.device_id
        )
        return family, row.used_at is not None

    async def use_refresh(self, token_hmac: bytes) -> None:
        await self._run(
            "UPDATE refresh_token SET used_at = now() WHERE token_hmac = :token", token=token_hmac
        )

    async def _revoke(self, column: str, value: UUID) -> None:
        await self._run(
            f"UPDATE refresh_family SET revoked_at = now()"
            f" WHERE {column} = :value AND revoked_at IS NULL",
            value=value,
        )

    async def revoke_family(self, family_id: UUID) -> None:
        await self._revoke("id", family_id)

    async def revoke_subject(self, subject_id: UUID) -> None:
        await self._revoke("subject_id", subject_id)

    async def revoke_device_sessions(self, device_id: UUID) -> None:
        await self._revoke("device_id", device_id)

    async def audit(
        self, actor_id: UUID, action: str, object_id: UUID, tenant_id: UUID | None
    ) -> None:
        await self._run(
            "INSERT INTO audit_log (id, tenant_id, actor_id, action, object_id, correlation_id)"
            " VALUES (:id, :tenant, :actor, :action, :object, :correlation)",
            id=uuid7(),
            tenant=tenant_id,
            actor=actor_id,
            action=action,
            object=object_id,
            correlation=current_correlation_id(),
        )

    async def _emit(
        self, tenant_id: UUID, aggregate_id: UUID, version: int, event: DomainEvent
    ) -> None:
        await append_outbox(
            self._connection,
            TOPIC,
            EventEnvelope(
                type=EVENT_TYPES[type(event)],
                tenant_id=tenant_id,
                aggregate_id=aggregate_id,
                aggregate_version=version,
                correlation_id=current_correlation_id(),
                data=asdict(event),
            ),
        )

    async def emit_tenant(self, tenant_id: UUID, event: DomainEvent) -> None:
        await self._emit(tenant_id, tenant_id, 1, event)

    async def emit_customer(
        self, tenant_ids: list[UUID], customer_id: UUID, event: DomainEvent
    ) -> None:
        result = await self._run(
            "UPDATE customer SET version = version + 1 WHERE id = :id RETURNING version",
            id=customer_id,
        )
        version = result.scalar_one()
        for tenant_id in tenant_ids:
            await self._emit(tenant_id, customer_id, version, event)

    async def replay(
        self, tenant_id: UUID, actor_id: UUID, route: str, key: str, digest: str
    ) -> dict[str, Any] | None:
        return await begin_idempotent(self._connection, tenant_id, actor_id, route, key, digest)

    async def remember(
        self, tenant_id: UUID, actor_id: UUID, route: str, key: str, response: dict[str, Any]
    ) -> None:
        stored = json.loads(json.dumps(response, default=str))
        await finish_idempotent(self._connection, tenant_id, actor_id, route, key, stored)


def make_scopes(app: AsyncEngine, auth: AsyncEngine, customer: AsyncEngine) -> Scopes:
    @asynccontextmanager
    async def auth_scope() -> AsyncIterator[Store]:
        async with auth.begin() as connection:
            yield SqlStore(connection)

    @asynccontextmanager
    async def tenant_scope(tenant_id: UUID) -> AsyncIterator[Store]:
        async with scoped_transaction(app, "app.tenant_id", tenant_id) as connection:
            yield SqlStore(connection)

    @asynccontextmanager
    async def customer_scope(customer_id: UUID) -> AsyncIterator[Store]:
        async with scoped_transaction(customer, "app.customer_id", customer_id) as connection:
            yield SqlStore(connection)

    return Scopes(auth_scope, tenant_scope, customer_scope)
