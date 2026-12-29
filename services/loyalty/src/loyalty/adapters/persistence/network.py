from dataclasses import asdict
from uuid import UUID, uuid7

from service_kit.repository import tenant_scope
from sqlalchemy.ext.asyncio import AsyncEngine

from loyalty.adapters.persistence.session import LoyaltySession
from loyalty.application.ports.network import NetworkFactory
from loyalty.domain.entities.account import Account
from loyalty.domain.policies.network import Agreement

FIELDS = (
    "id, issuer_id, receiver_id, issuer_name, receiver_name, cents_per_point,"
    " exposure_limit_cents, terms_version, version, status"
)


class SqlNetworkStore(LoyaltySession):
    async def act_for_issuer(self, issuer_id: UUID) -> None:
        await self._run("SELECT set_config('app.issuer_id', :issuer, true)", issuer=str(issuer_id))

    async def agreements(self) -> list[tuple[Agreement, int]]:
        rows = await self._run(
            f"SELECT {FIELDS}, (SELECT coalesce(sum(e.amount_cents), 0)::bigint"
            " FROM settlement_entry e WHERE e.agreement_id = network_agreement.id"
            " AND e.tenant_id = :tenant_id) AS outstanding FROM network_agreement"
            " WHERE :tenant_id IN (issuer_id, receiver_id) ORDER BY id DESC LIMIT 100",
        )
        return [
            (
                Agreement(**{k: v for k, v in row._mapping.items() if k != "outstanding"}),
                row.outstanding,
            )
            for row in rows
        ]

    async def lock_agreement(self, agreement_id: UUID) -> Agreement | None:
        row = (
            await self._run(
                f"SELECT {FIELDS} FROM network_agreement WHERE id = :id"
                " AND :tenant_id IN (issuer_id, receiver_id) FOR UPDATE",
                id=agreement_id,
            )
        ).first()
        return Agreement(**row._mapping) if row else None

    async def add_agreement(self, agreement: Agreement) -> bool:
        result = await self._run(
            f"INSERT INTO network_agreement ({FIELDS}) VALUES (:id, :issuer_id, :receiver_id,"
            " :issuer_name, :receiver_name, :cents_per_point, :exposure_limit_cents,"
            " :terms_version, :version, :status) ON CONFLICT DO NOTHING",
            **asdict(agreement),
        )
        return result.rowcount == 1

    async def set_agreement(self, agreement: Agreement) -> None:
        await self._run(
            "UPDATE network_agreement SET status = :status, receiver_name = :name,"
            " version = :version WHERE id = :id",
            id=agreement.id,
            status=agreement.status,
            name=agreement.receiver_name,
            version=agreement.version,
        )

    async def outstanding(self, agreement_id: UUID, receiver_id: UUID) -> int:
        result = await self._run(
            "SELECT coalesce(sum(amount_cents), 0)::bigint FROM settlement_entry"
            " WHERE agreement_id = :id AND tenant_id = :tenant",
            id=agreement_id,
            tenant=receiver_id,
        )
        return int(result.scalar_one())

    async def add_transfer(
        self, transfer_id: UUID, agreement: Agreement, amounts: dict[UUID, int], kind: str
    ) -> None:
        for tenant_id, amount in amounts.items():
            await self._run(
                "INSERT INTO settlement_entry (id, transfer_id, agreement_id, issuer_id,"
                " receiver_id, tenant_id, amount_cents, kind) VALUES (:id, :transfer, :agreement,"
                " :issuer, :receiver, :tenant, :amount, :kind)",
                id=uuid7(),
                transfer=transfer_id,
                agreement=agreement.id,
                issuer=agreement.issuer_id,
                receiver=agreement.receiver_id,
                tenant=tenant_id,
                amount=amount,
                kind=kind,
            )

    async def lock_account(self, issuer_id: UUID, account_id: UUID) -> Account | None:
        row = (
            await self._run(
                "SELECT id, tenant_id, customer_id, program_id, balance, version"
                " FROM loyalty_account WHERE tenant_id = :issuer AND id = :id FOR UPDATE",
                issuer=issuer_id,
                id=account_id,
            )
        ).first()
        return Account(**row._mapping) if row else None

    async def spend(self, account: Account, points: int, redemption_id: UUID) -> None:
        await self._run(
            "INSERT INTO loyalty_ledger (id, tenant_id, account_id, kind, delta, source_type,"
            " source_id) VALUES (:id, :issuer, :account, 'REDEEM', :delta, 'NETWORK', :source)",
            id=uuid7(),
            issuer=account.tenant_id,
            account=account.id,
            delta=-points,
            source=redemption_id,
        )
        await self._run(
            "UPDATE loyalty_account SET balance = :balance, version = :version"
            " WHERE tenant_id = :issuer AND id = :id",
            issuer=account.tenant_id,
            id=account.id,
            balance=account.balance,
            version=account.version,
        )
        await self._publish(
            account.tenant_id,
            "network.redeemed",
            account.id,
            account.version,
            {
                "account_id": account.id,
                "customer_id": account.customer_id,
                "redemption_id": redemption_id,
                "units": points,
                "balance": account.balance,
            },
        )

    async def add_redemption(
        self,
        redemption_id: UUID,
        agreement: Agreement,
        account_id: UUID,
        points: int,
        value: int,
        cashier_id: UUID,
        branch_id: UUID,
    ) -> None:
        await self._run(
            "INSERT INTO network_redemption (id, agreement_id, issuer_id, receiver_id, account_id,"
            " points, value_cents, cashier_id, branch_id) VALUES (:id, :agreement, :issuer,"
            " :receiver, :account, :points, :value, :cashier, :branch)",
            id=redemption_id,
            agreement=agreement.id,
            issuer=agreement.issuer_id,
            receiver=agreement.receiver_id,
            account=account_id,
            points=points,
            value=value,
            cashier=cashier_id,
            branch=branch_id,
        )


def network_factory(engine: AsyncEngine) -> NetworkFactory:
    return tenant_scope(SqlNetworkStore, engine)
