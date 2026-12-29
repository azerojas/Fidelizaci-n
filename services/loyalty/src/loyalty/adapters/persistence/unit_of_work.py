import json
from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID, uuid7

from service_kit.messaging import claim_inbox
from service_kit.repository import tenant_scope
from sqlalchemy import Row
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from loyalty.adapters.persistence.rules import dump_rule, load_rule
from loyalty.adapters.persistence.session import LoyaltySession
from loyalty.application.errors import ActiveProgramExists
from loyalty.application.ports.unit_of_work import (
    Debt,
    Movement,
    UnitOfWorkFactory,
)
from loyalty.domain.entities.account import Account
from loyalty.domain.entities.design import CardColor, CardDesign, CardFinish, CardIcon, CardShape
from loyalty.domain.entities.program import Program, ProgramStatus, Reward
from loyalty.domain.events import EVENT_TYPES, DomainEvent
from loyalty.domain.policies.expiry import Entry

PROGRAM = (
    "SELECT id, tenant_id, name, kind, rule, status, version,"
    " card_shape, card_color, card_finish, card_icon, card_phrase FROM program"
)
ACCOUNT = (
    "SELECT id, tenant_id, customer_id, program_id, balance, version"
    " FROM loyalty_account WHERE tenant_id = :tenant_id"
)
REWARD = "SELECT id, program_id, name, cost FROM reward WHERE tenant_id = :tenant_id AND active"


def load_design(row: Row[Any]) -> CardDesign:
    return CardDesign(
        CardShape(row.card_shape),
        CardColor(row.card_color),
        CardFinish(row.card_finish),
        CardIcon(row.card_icon),
        row.card_phrase,
    )


def _program(row: Row[Any]) -> Program:
    return Program(
        row.id,
        row.tenant_id,
        row.name,
        load_rule(row.kind, row.rule),
        ProgramStatus(row.status),
        row.version,
        load_design(row),
    )


def _account(row: Row[Any]) -> Account:
    return Account(row.id, row.tenant_id, row.customer_id, row.program_id, row.balance, row.version)


def _reward(row: Row[Any]) -> Reward:
    return Reward(row.id, row.program_id, row.name, row.cost)


class SqlLoyaltyUnitOfWork(LoyaltySession):
    async def lock_source(self, source_type: str, source_id: UUID) -> None:
        await self.lock(f"{source_type}:{source_id}")

    async def claim_event(self, consumer: str, event_id: UUID) -> bool:
        return await claim_inbox(self._connection, consumer, event_id)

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
                shape=program.design.shape,
                color=program.design.color,
                finish=program.design.finish,
                icon=program.design.icon,
                phrase=program.design.phrase,
            )
        except IntegrityError as exc:
            if "program_one_active_uq" in str(exc.orig):
                raise ActiveProgramExists from exc
            raise

    async def add_program(self, program: Program) -> None:
        await self._write_program(
            "INSERT INTO program (id, tenant_id, name, kind, rule, status, version,"
            " card_shape, card_color, card_finish, card_icon, card_phrase) VALUES"
            " (:id, :tenant_id, :name, :kind, CAST(:rule AS jsonb), :status, :version,"
            " :shape, :color, :finish, :icon, :phrase)",
            program,
        )

    async def save_program(self, program: Program) -> None:
        await self._write_program(
            "UPDATE program SET name = :name, kind = :kind, rule = CAST(:rule AS jsonb),"
            " status = :status, version = :version, card_shape = :shape, card_color = :color,"
            " card_finish = :finish, card_icon = :icon, card_phrase = :phrase"
            " WHERE tenant_id = :tenant_id AND id = :id",
            program,
        )

    async def logo_id(self) -> UUID | None:
        row = (await self._run("SELECT id FROM card_logo WHERE tenant_id = :tenant_id")).first()
        return row.id if row else None

    async def save_logo(self, logo_id: UUID, content: bytes) -> None:
        await self._run(
            "INSERT INTO card_logo (tenant_id, id, content) VALUES (:tenant_id, :id, :content)"
            " ON CONFLICT (tenant_id) DO UPDATE SET id = excluded.id, content = excluded.content,"
            " created_at = now()",
            id=logo_id,
            content=content,
        )

    async def delete_logo(self) -> None:
        await self._run("DELETE FROM card_logo WHERE tenant_id = :tenant_id")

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

    async def resolve_debt(self, debt_id: UUID) -> bool:
        result = await self._run(
            "UPDATE loyalty_debt SET status = 'RESOLVED' WHERE tenant_id = :tenant_id"
            " AND id = :id AND status = 'OPEN'",
            id=debt_id,
        )
        return result.rowcount == 1

    async def entries(self, account_id: UUID) -> list[Entry]:
        rows = await self._run(
            "SELECT kind, delta, source_id, created_at FROM loyalty_ledger"
            " WHERE tenant_id = :tenant_id AND account_id = :account ORDER BY created_at, id",
            account=account_id,
        )
        return [Entry(**row._mapping) for row in rows]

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

    async def emit(
        self, account: Account, event: DomainEvent, causation_id: UUID | None = None
    ) -> None:
        await self._publish(
            self.tenant_id,
            EVENT_TYPES[type(event)],
            account.id,
            account.version,
            asdict(event),
            causation_id,
        )


def unit_of_work_factory(engine: AsyncEngine) -> UnitOfWorkFactory:
    return tenant_scope(SqlLoyaltyUnitOfWork, engine)
