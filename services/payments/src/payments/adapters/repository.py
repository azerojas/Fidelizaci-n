from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID

from service_kit.repository import SqlRepository
from sqlalchemy import Row

from payments.domain.matching import Candidate
from payments.domain.models import Intent, Payment, Source

PAYMENT = (
    "SELECT id, branch_id, wallet, amount_cents, status, customer_id, payer_name_enc,"
    " payer_name_hmac, occurred_at, version, booking_id FROM payment_event"
    " WHERE tenant_id = :tenant_id"
)
INTENT = (
    "SELECT id, branch_id, customer_id, amount_cents, status, expires_at, booking_id, cash"
    " FROM payment_intent"
)
SOURCE = (
    "SELECT id, tenant_id, branch_id, kind, is_primary, public_key, last_seen_at"
    " FROM payment_source"
)

UNDECIDED = (
    "EXISTS (SELECT 1 FROM payment_event p WHERE p.tenant_id = i.tenant_id"
    " AND p.branch_id = i.branch_id AND p.amount_cents = i.amount_cents"
    " AND p.status IN ('REVIEW', 'UNMATCHED')"
    " AND p.occurred_at BETWEEN i.created_at - interval '1 minute' AND i.expires_at)"
)


def to_payment(row: Row[Any] | None) -> Payment | None:
    return Payment(**row._mapping) if row else None


class PaymentRepository(SqlRepository):
    topic = "payments-events"

    async def add_payment(
        self, payment: Payment, source: str, external_id: str, operation_hmac: bytes | None
    ) -> bool:
        result = await self._run(
            "INSERT INTO payment_event (id, tenant_id, branch_id, source, external_id, wallet,"
            " amount_cents, payer_name_enc, payer_name_hmac, operation_hmac, status, customer_id,"
            " occurred_at, version, booking_id) VALUES (:id, :tenant_id, :branch_id, :source,"
            " :external_id, :wallet, :amount_cents, :payer_name_enc, :payer_name_hmac, :operation,"
            " :status, :customer_id, :occurred_at, :version, :booking_id)"
            " ON CONFLICT (tenant_id, source, external_id) DO NOTHING",
            source=source,
            external_id=external_id,
            operation=operation_hmac,
            **asdict(payment),
        )
        return result.rowcount == 1

    async def payment_by_operation(self, wallet: str, operation_hmac: bytes) -> Payment | None:
        return to_payment(
            (
                await self._run(
                    f"{PAYMENT} AND wallet = :wallet AND operation_hmac = :operation FOR UPDATE",
                    wallet=wallet,
                    operation=operation_hmac,
                )
            ).first()
        )

    async def lock_payment(self, payment_id: UUID) -> Payment | None:
        return to_payment(
            (await self._run(f"{PAYMENT} AND id = :id FOR UPDATE", id=payment_id)).first()
        )

    async def payments(self, status: str, branch_id: UUID | None) -> list[Payment]:
        rows = await self._run(
            f"{PAYMENT} AND status = :status"
            " AND (CAST(:branch AS uuid) IS NULL OR branch_id = :branch)"
            " ORDER BY occurred_at DESC LIMIT 100",
            status=status,
            branch=branch_id,
        )
        return [Payment(**row._mapping) for row in rows]

    async def payers(self) -> list[Row[Any]]:
        rows = await self._run(
            "SELECT DISTINCT ON (customer_id) customer_id, id, payer_name_enc FROM payment_event"
            " WHERE tenant_id = :tenant_id AND status = 'MATCHED' AND payer_name_enc IS NOT NULL"
            " ORDER BY customer_id, occurred_at DESC LIMIT 1000"
        )
        return list(rows)

    async def settle(
        self, payment_id: UUID, status: str, customer_id: UUID | None, booking_id: UUID | None
    ) -> int:
        result = await self._run(
            "UPDATE payment_event SET status = :status, customer_id = :customer,"
            " booking_id = :booking, version = version + 1"
            " WHERE tenant_id = :tenant_id AND id = :id RETURNING version",
            id=payment_id,
            status=status,
            customer=customer_id,
            booking=booking_id,
        )
        return int(result.scalar_one())

    async def candidates(
        self, branch_id: UUID, amount: int, moment: datetime, name_hmac: bytes | None
    ) -> list[Candidate]:
        rows = await self._run(
            "SELECT i.id, i.customer_id, EXISTS (SELECT 1 FROM payer_alias a"
            " WHERE a.tenant_id = i.tenant_id AND a.name_hmac = :name AND NOT a.disabled"
            " AND a.customer_id = i.customer_id) AS known FROM payment_intent i"
            " WHERE i.tenant_id = :tenant_id AND i.branch_id = :branch"
            " AND i.amount_cents = :amount AND i.status = 'OPEN' AND NOT i.cash"
            " AND i.created_at <= CAST(:moment AS timestamptz) + interval '1 minute'"
            " AND i.expires_at >= :moment ORDER BY i.id FOR UPDATE",
            branch=branch_id,
            amount=amount,
            moment=moment,
            name=name_hmac,
        )
        return [Candidate(row.id, row.customer_id, row.known) for row in rows]

    async def add_claim(self, payment_id: UUID, customer_id: UUID) -> None:
        await self._run(
            "INSERT INTO payment_claim (tenant_id, payment_id, customer_id)"
            " VALUES (:tenant_id, :payment, :customer) ON CONFLICT DO NOTHING",
            payment=payment_id,
            customer=customer_id,
        )

    async def claims(self, payment_id: UUID) -> list[UUID]:
        rows = await self._run(
            "SELECT customer_id FROM payment_claim WHERE tenant_id = :tenant_id"
            " AND payment_id = :payment ORDER BY created_at LIMIT 20",
            payment=payment_id,
        )
        return [row.customer_id for row in rows]

    async def people(self, payments: list[UUID]) -> dict[UUID, list[UUID]]:
        rows = await self._run(
            "SELECT p.id AS payment_id, found.customer_id FROM payment_event p"
            " CROSS JOIN LATERAL ((SELECT 1 AS source, i.customer_id,"
            " row_number() OVER (ORDER BY i.id) AS place FROM payment_intent i"
            " WHERE i.tenant_id = p.tenant_id AND i.branch_id = p.branch_id"
            " AND i.amount_cents = p.amount_cents AND i.status = 'OPEN' AND NOT i.cash"
            " AND i.created_at <= p.occurred_at + interval '1 minute'"
            " AND i.expires_at >= p.occurred_at)"
            " UNION ALL (SELECT 2, c.customer_id, row_number() OVER (ORDER BY c.created_at)"
            " FROM payment_claim c WHERE c.tenant_id = p.tenant_id AND c.payment_id = p.id"
            " ORDER BY c.created_at LIMIT 20)) found"
            " WHERE p.tenant_id = :tenant_id AND p.id = ANY(:payments)"
            " ORDER BY p.id, found.source, found.place",
            payments=payments,
        )
        result: dict[UUID, list[UUID]] = {}
        for row in rows:
            people = result.setdefault(row.payment_id, [])
            if row.customer_id not in people:
                people.append(row.customer_id)
        return result

    async def unmatched(self, branch_id: UUID, amount: int, since: datetime) -> list[UUID]:
        rows = await self._run(
            "SELECT id FROM payment_event WHERE tenant_id = :tenant_id AND branch_id = :branch"
            " AND amount_cents = :amount AND status IN ('UNMATCHED', 'REVIEW')"
            " AND occurred_at >= :since ORDER BY occurred_at DESC LIMIT 20",
            branch=branch_id,
            amount=amount,
            since=since,
        )
        return [row.id for row in rows]

    async def add_intent(self, intent: Intent, created_at: datetime) -> None:
        await self._run(
            "INSERT INTO payment_intent (id, tenant_id, branch_id, customer_id, amount_cents,"
            " status, expires_at, booking_id, cash, created_at) VALUES (:id, :tenant_id,"
            " :branch_id, :customer_id, :amount_cents, :status, :expires_at, :booking_id, :cash,"
            " :created_at)",
            created_at=created_at,
            **asdict(intent),
        )

    async def intent(self, intent_id: UUID) -> Intent | None:
        row = (
            await self._run(f"{INTENT} WHERE tenant_id = :tenant_id AND id = :id", id=intent_id)
        ).first()
        return Intent(**row._mapping) if row else None

    async def lock_intent(self, intent_id: UUID) -> Intent | None:
        row = (
            await self._run(
                f"{INTENT} WHERE tenant_id = :tenant_id AND id = :id FOR UPDATE", id=intent_id
            )
        ).first()
        return Intent(**row._mapping) if row else None

    async def close_intent(self, intent_id: UUID, status: str = "MATCHED") -> None:
        await self._run(
            "UPDATE payment_intent SET status = :status WHERE tenant_id = :tenant_id AND id = :id",
            id=intent_id,
            status=status,
        )

    async def cancel_cash(self, branch_id: UUID, customer_id: UUID) -> None:
        await self._run(
            "UPDATE payment_intent SET status = 'CANCELLED' WHERE tenant_id = :tenant_id"
            " AND branch_id = :branch AND customer_id = :customer AND cash AND status = 'OPEN'",
            branch=branch_id,
            customer=customer_id,
        )

    async def cancel_requests(self, branch_id: UUID, customer_id: UUID) -> None:
        await self._run(
            "UPDATE payment_intent SET status = 'CANCELLED' WHERE tenant_id = :tenant_id"
            " AND branch_id = :branch AND customer_id = :customer AND booking_id IS NULL"
            " AND status = 'OPEN'",
            branch=branch_id,
            customer=customer_id,
        )

    async def requests(self, branch_id: UUID | None) -> list[Intent]:
        rows = await self._run(
            "SELECT i.id, i.branch_id, i.customer_id, i.amount_cents, i.status, i.expires_at,"
            " i.booking_id, i.cash FROM (SELECT DISTINCT ON (customer_id) * FROM payment_intent"
            " WHERE tenant_id = :tenant_id AND branch_id = :branch AND booking_id IS NULL"
            " AND status = 'OPEN' AND expires_at > now()"
            " ORDER BY customer_id, created_at DESC) i"
            " WHERE i.cash OR ((i.created_at < now() - interval '1 minute' OR NOT EXISTS"
            " (SELECT 1 FROM payment_source s WHERE s.tenant_id = i.tenant_id"
            " AND s.branch_id = i.branch_id AND s.active AND (s.kind = 'notipagos'"
            " OR s.kind = 'android' AND s.public_key IS NOT NULL)))"
            f" AND NOT {UNDECIDED}) ORDER BY i.created_at LIMIT 50",
            branch=branch_id,
        )
        return [Intent(**row._mapping) for row in rows]

    async def has_arrived(self, intent_id: UUID) -> bool:
        result = await self._run(
            f"SELECT {UNDECIDED} FROM payment_intent i"
            " WHERE i.tenant_id = :tenant_id AND i.id = :id",
            id=intent_id,
        )
        return bool(result.scalar_one())

    async def approved_by_hand(
        self, branch_id: UUID, amount: int, moment: datetime
    ) -> tuple[UUID, UUID] | None:
        row = (
            await self._run(
                "SELECT p.id, p.customer_id FROM payment_event p JOIN payment_intent i"
                " ON i.tenant_id = p.tenant_id"
                " AND i.id = CASE WHEN p.source = 'hand' THEN CAST(p.external_id AS uuid) END"
                " WHERE p.tenant_id = :tenant_id AND p.branch_id = :branch"
                " AND p.source = 'hand' AND p.status = 'MATCHED' AND p.amount_cents = :amount"
                " AND p.occurred_at >= CAST(:moment AS timestamptz) - interval '1 minute'"
                " AND i.created_at <= CAST(:moment AS timestamptz) + interval '1 minute'"
                " AND NOT EXISTS (SELECT 1 FROM payment_event r"
                " WHERE r.tenant_id = p.tenant_id AND r.repeats = p.id)"
                " ORDER BY p.occurred_at LIMIT 1",
                branch=branch_id,
                amount=amount,
                moment=moment,
            )
        ).first()
        return (row.id, row.customer_id) if row else None

    async def mark_repeat(self, payment_id: UUID, original_id: UUID) -> None:
        await self._run(
            "UPDATE payment_event SET repeats = :original"
            " WHERE tenant_id = :tenant_id AND id = :id",
            id=payment_id,
            original=original_id,
        )

    async def verified_alias(self, name_hmac: bytes, threshold: int) -> UUID | None:
        row = (
            await self._run(
                "SELECT customer_id FROM payer_alias WHERE tenant_id = :tenant_id"
                " AND name_hmac = :name AND NOT disabled AND confirmations >= :threshold",
                name=name_hmac,
                threshold=threshold,
            )
        ).first()
        return row.customer_id if row else None

    async def confirm_alias(self, name_hmac: bytes, customer_id: UUID) -> None:
        await self.lock(f"alias:{name_hmac.hex()}")
        await self._run(
            "INSERT INTO payer_alias (tenant_id, name_hmac, customer_id, confirmations)"
            " VALUES (:tenant_id, :name, :customer, 1)"
            " ON CONFLICT (tenant_id, name_hmac, customer_id)"
            " DO UPDATE SET confirmations = payer_alias.confirmations + 1",
            name=name_hmac,
            customer=customer_id,
        )
        await self._run(
            "UPDATE payer_alias SET disabled = true WHERE tenant_id = :tenant_id"
            " AND name_hmac = :name AND (SELECT count(*) FROM payer_alias p"
            " WHERE p.tenant_id = :tenant_id AND p.name_hmac = :name) > 1",
            name=name_hmac,
        )

    async def stamp_without_scan(self) -> bool:
        row = (
            await self._run(
                "SELECT stamp_without_scan FROM payment_settings WHERE tenant_id = :tenant_id"
            )
        ).first()
        return bool(row and row.stamp_without_scan)

    async def set_stamp_without_scan(self, enabled: bool) -> None:
        await self._run(
            "INSERT INTO payment_settings (tenant_id, stamp_without_scan) VALUES (:tenant_id, :on)"
            " ON CONFLICT (tenant_id) DO UPDATE"
            " SET stamp_without_scan = excluded.stamp_without_scan",
            on=enabled,
        )

    async def add_source(self, source: Source, key_hmac: bytes | None) -> None:
        await self._run(
            "INSERT INTO payment_source (id, tenant_id, branch_id, kind, is_primary, public_key,"
            " key_hmac) VALUES (:id, :tenant_id, :branch_id, :kind, :is_primary, :public_key,"
            " :key)",
            id=source.id,
            branch_id=source.branch_id,
            kind=source.kind,
            is_primary=source.is_primary,
            public_key=source.public_key,
            key=key_hmac,
        )

    async def sources(self) -> list[Source]:
        rows = await self._run(
            f"{SOURCE} WHERE tenant_id = :tenant_id AND active ORDER BY id LIMIT 100"
        )
        return [Source(**row._mapping) for row in rows]

    async def revoke_source(self, source_id: UUID) -> bool:
        result = await self._run(
            "UPDATE payment_source SET active = false WHERE tenant_id = :tenant_id AND id = :id",
            id=source_id,
        )
        return result.rowcount == 1

    async def pair_device(self, source_id: UUID, public_key: str) -> None:
        await self._run(
            "UPDATE payment_source SET public_key = :key, key_hmac = NULL"
            " WHERE tenant_id = :tenant_id AND id = :id",
            id=source_id,
            key=public_key,
        )

    async def mark_seen(self, source_id: UUID) -> None:
        await self._run(
            "UPDATE payment_source SET last_seen_at = now()"
            " WHERE tenant_id = :tenant_id AND id = :id",
            id=source_id,
        )

    async def use_nonce(self, source_id: UUID, nonce: str) -> bool:
        result = await self._run(
            "INSERT INTO device_nonce (tenant_id, source_id, nonce)"
            " VALUES (:tenant_id, :source, :nonce) ON CONFLICT DO NOTHING",
            source=source_id,
            nonce=nonce,
        )
        return result.rowcount == 1
