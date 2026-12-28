import json
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from service_kit.context import current_correlation_id
from service_kit.db import scoped_transaction
from service_kit.events import EventEnvelope
from service_kit.idempotency import begin_idempotent, body_hash, finish_idempotent
from service_kit.messaging import append_outbox, claim_inbox
from sqlalchemy import CursorResult, Row, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from loyalty.adapters.persistence.rules import dump_rule, load_rule
from loyalty.application.errors import ActiveProgramExists
from loyalty.application.ports.unit_of_work import (
    Debt,
    LoyaltyUnitOfWork,
    Movement,
    UnitOfWorkFactory,
)
from loyalty.domain.entities.account import Account
from loyalty.domain.entities.program import Program, ProgramStatus, Reward
from loyalty.domain.events import EVENT_TYPES, DomainEvent

TOPIC = "loyalty-events"
PROGRAM = "SELECT id, tenant_id, name, kind, rule, status, version FROM program"
ACCOUNT = (
    "SELECT id, tenant_id, customer_id, program_id, balance, version"
    " FROM loyalty_account WHERE tenant_id = :tenant_id"
)
REWARD = "SELECT id, program_id, name, cost FROM reward WHERE tenant_id = :tenant_id AND active"


def _program(row: Row[Any]) -> Program:
    return Program(
        row.id,
        row.tenant_id,
        row.name,
        load_rule(row.kind, row.rule),
        ProgramStatus(row.status),
        row.version,
    )


def _account(row: Row[Any]) -> Account:
    return Account(row.id, row.tenant_id, row.customer_id, row.program_id, row.balance, row.version)


def _reward(row: Row[Any]) -> Reward:
    return Reward(row.id, row.program_id, row.name, row.cost)


class SqlLoyaltyUnitOfWork:
    def __init__(self, connection: AsyncConnection, tenant_id: UUID) -> None:
        self._connection = connection
        self.tenant_id = tenant_id

    async def _run(self, sql: str, **params: Any) -> CursorResult[Any]:
        return await self._connection.execute(text(sql), {"tenant_id": self.tenant_id} | params)

    async def lock_source(self, source_type: str, source_id: UUID) -> None:
        await self._connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
            {"name": f"{self.tenant_id}:{source_type}:{source_id}"},
        )

    async def claim_event(self, consumer: str, event_id: UUID) -> bool:
        return await claim_inbox(self._connection, consumer, event_id)

    async def consume_token(self, jti: UUID, expires_at: datetime) -> bool:
        result = await self._run(
            "INSERT INTO used_token (jti, tenant_id, expires_at)"
            " VALUES (:jti, :tenant_id, :expires_at) ON CONFLICT DO NOTHING",
            jti=jti,
            expires_at=expires_at,
        )
        return result.rowcount == 1

    async def replay(
        self, actor_id: UUID, route: str, key: str, body: dict[str, Any]
    ) -> dict[str, Any] | None:
        return await begin_idempotent(
            self._connection, self.tenant_id, actor_id, route, key, body_hash(body)
        )

    async def remember(
        self, actor_id: UUID, route: str, key: str, response: dict[str, Any]
    ) -> None:
        await finish_idempotent(self._connection, self.tenant_id, actor_id, route, key, response)

    async def active_program(self) -> Program | None:
        row = (
            await self._run(f"{PROGRAM} WHERE tenant_id = :tenant_id AND status = 'ACTIVE'")
        ).first()
        return _program(row) if row else None

    async def programs(self) -> list[Program]:
        rows = await self._run(
            f"{PROGRAM} WHERE tenant_id = :tenant_id ORDER BY created_at DESC LIMIT 100"
        )
        return [_program(row) for row in rows]

    async def lock_program(self, program_id: UUID) -> Program | None:
        row = (
            await self._run(
                f"{PROGRAM} WHERE tenant_id = :tenant_id AND id = :id FOR UPDATE", id=program_id
            )
        ).first()
        return _program(row) if row else None

    async def _write_program(self, sql: str, program: Program) -> None:
        try:
            await self._run(
                sql,
                id=program.id,
                name=program.name,
                kind=program.rule.kind,
                rule=json.dumps(dump_rule(program.rule)),
                status=program.status,
                version=program.version,
            )
        except IntegrityError as exc:
            if "program_one_active_uq" in str(exc.orig):
                raise ActiveProgramExists from exc
            raise

    async def add_program(self, program: Program) -> None:
        await self._write_program(
            "INSERT INTO program (id, tenant_id, name, kind, rule, status, version) VALUES"
            " (:id, :tenant_id, :name, :kind, CAST(:rule AS jsonb), :status, :version)",
            program,
        )

    async def save_program(self, program: Program) -> None:
        await self._write_program(
            "UPDATE program SET name = :name, kind = :kind, rule = CAST(:rule AS jsonb),"
            " status = :status, version = :version WHERE tenant_id = :tenant_id AND id = :id",
            program,
        )

    async def add_reward(self, reward: Reward) -> None:
        await self._run(
            "INSERT INTO reward (id, tenant_id, program_id, name, cost)"
            " VALUES (:id, :tenant_id, :program_id, :name, :cost)",
            id=reward.id,
            program_id=reward.program_id,
            name=reward.name,
            cost=reward.cost,
        )

    async def rewards(self, program_id: UUID) -> list[Reward]:
        rows = await self._run(
            f"{REWARD} AND program_id = :program_id ORDER BY cost, id", program_id=program_id
        )
        return [_reward(row) for row in rows]

    async def reward(self, reward_id: UUID) -> Reward | None:
        row = (await self._run(f"{REWARD} AND id = :id", id=reward_id)).first()
        return _reward(row) if row else None

    async def open_account(self, customer_id: UUID, program_id: UUID) -> Account:
        await self._run(
            "INSERT INTO loyalty_account (id, tenant_id, customer_id, program_id)"
            " VALUES (:id, :tenant_id, :customer_id, :program_id) ON CONFLICT DO NOTHING",
            id=uuid7(),
            customer_id=customer_id,
            program_id=program_id,
        )
        account = await self.lock_account(customer_id, program_id)
        assert account is not None
        return account

    async def lock_account(self, customer_id: UUID, program_id: UUID) -> Account | None:
        row = (
            await self._run(
                f"{ACCOUNT} AND customer_id = :customer_id AND program_id = :program_id FOR UPDATE",
                customer_id=customer_id,
                program_id=program_id,
            )
        ).first()
        return _account(row) if row else None

    async def lock_account_by_id(self, account_id: UUID) -> Account:
        return _account(
            (await self._run(f"{ACCOUNT} AND id = :id FOR UPDATE", id=account_id)).one()
        )

    async def save_account(self, account: Account) -> None:
        await self._run(
            "UPDATE loyalty_account SET balance = :balance, version = :version"
            " WHERE tenant_id = :tenant_id AND id = :id",
            id=account.id,
            balance=account.balance,
            version=account.version,
        )

    async def add_movement(self, movement: Movement) -> None:
        await self._run(
            "INSERT INTO loyalty_ledger (id, tenant_id, account_id, kind, delta, source_type,"
            " source_id, actor_id, reason) VALUES (:id, :tenant_id, :account_id, :kind, :delta,"
            " :source_type, :source_id, :actor_id, :reason)",
            id=uuid7(),
            **asdict(movement),
        )

    async def earning(self, source_type: str, source_id: UUID) -> Movement | None:
        row = (
            await self._run(
                "SELECT account_id, kind, delta, source_type, source_id, actor_id, reason"
                " FROM loyalty_ledger WHERE tenant_id = :tenant_id AND kind = 'EARN'"
                " AND source_type = :source_type AND source_id = :source_id",
                source_type=source_type,
                source_id=source_id,
            )
        ).first()
        return Movement(**row._mapping) if row else None

    async def earnings_since(self, account_id: UUID, since: datetime) -> int:
        result = await self._run(
            "SELECT count(*) FROM loyalty_ledger WHERE tenant_id = :tenant_id"
            " AND account_id = :account_id AND kind = 'EARN' AND created_at >= :since",
            account_id=account_id,
            since=since,
        )
        return int(result.scalar_one())

    async def void_source(self, source_type: str, source_id: UUID) -> bool:
        result = await self._run(
            "INSERT INTO voided_source (tenant_id, source_type, source_id)"
            " VALUES (:tenant_id, :source_type, :source_id) ON CONFLICT DO NOTHING",
            source_type=source_type,
            source_id=source_id,
        )
        return result.rowcount == 1

    async def is_voided(self, source_type: str, source_id: UUID) -> bool:
        result = await self._run(
            "SELECT 1 FROM voided_source WHERE tenant_id = :tenant_id"
            " AND source_type = :source_type AND source_id = :source_id",
            source_type=source_type,
            source_id=source_id,
        )
        return result.first() is not None

    async def add_debt(
        self, account_id: UUID, amount: int, source_type: str, source_id: UUID
    ) -> None:
        await self._run(
            "INSERT INTO loyalty_debt (id, tenant_id, account_id, amount, source_type, source_id)"
            " VALUES (:id, :tenant_id, :account_id, :amount, :source_type, :source_id)",
            id=uuid7(),
            account_id=account_id,
            amount=amount,
            source_type=source_type,
            source_id=source_id,
        )

    async def open_debts(self, limit: int) -> list[Debt]:
        rows = await self._run(
            "SELECT id, account_id, amount, created_at FROM loyalty_debt"
            " WHERE tenant_id = :tenant_id AND status = 'OPEN' ORDER BY created_at LIMIT :limit",
            limit=limit,
        )
        return [Debt(**row._mapping) for row in rows]

    async def add_redemption(
        self,
        redemption_id: UUID,
        account_id: UUID,
        reward: Reward,
        cashier_id: UUID,
        branch_id: UUID,
    ) -> None:
        await self._run(
            "INSERT INTO redemption (id, tenant_id, account_id, reward_id, cost, cashier_id,"
            " branch_id) VALUES (:id, :tenant_id, :account_id, :reward_id, :cost, :cashier_id,"
            " :branch_id)",
            id=redemption_id,
            account_id=account_id,
            reward_id=reward.id,
            cost=reward.cost,
            cashier_id=cashier_id,
            branch_id=branch_id,
        )

    async def audit(
        self, actor_id: UUID, action: str, object_id: UUID, details: dict[str, Any]
    ) -> None:
        await self._run(
            "INSERT INTO audit_log (id, tenant_id, actor_id, action, object_id, details,"
            " correlation_id) VALUES (:id, :tenant_id, :actor_id, :action, :object_id,"
            " CAST(:details AS jsonb), :correlation_id)",
            id=uuid7(),
            actor_id=actor_id,
            action=action,
            object_id=object_id,
            details=json.dumps(details),
            correlation_id=current_correlation_id(),
        )

    async def emit(
        self, account: Account, event: DomainEvent, causation_id: UUID | None = None
    ) -> None:
        await append_outbox(
            self._connection,
            TOPIC,
            EventEnvelope(
                type=EVENT_TYPES[type(event)],
                tenant_id=self.tenant_id,
                aggregate_id=account.id,
                aggregate_version=account.version,
                correlation_id=current_correlation_id(),
                causation_id=causation_id,
                data=asdict(event),
            ),
        )


def unit_of_work_factory(engine: AsyncEngine) -> UnitOfWorkFactory:
    @asynccontextmanager
    async def open_unit(tenant_id: UUID) -> AsyncIterator[LoyaltyUnitOfWork]:
        async with scoped_transaction(engine, "app.tenant_id", tenant_id) as connection:
            yield SqlLoyaltyUnitOfWork(connection, tenant_id)

    def factory(tenant_id: UUID) -> AbstractAsyncContextManager[LoyaltyUnitOfWork]:
        return open_unit(tenant_id)

    return factory
