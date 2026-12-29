from uuid import UUID

from service_kit.db import scoped_transaction
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from loyalty.adapters.persistence.network import FIELDS
from loyalty.adapters.persistence.unit_of_work import load_design
from loyalty.application.ports.cards import Card, CardReward
from loyalty.domain.policies.network import Agreement

CARDS = text(
    "SELECT a.id, a.tenant_id, a.balance, p.id AS program_id, p.name, p.kind,"
    " p.card_shape, p.card_color, p.card_finish, p.card_icon, p.card_phrase, l.id AS logo_id"
    " FROM loyalty_account a JOIN program p ON p.tenant_id = a.tenant_id AND p.id = a.program_id"
    " LEFT JOIN card_logo l ON l.tenant_id = a.tenant_id"
    " WHERE a.customer_id = :customer_id ORDER BY a.created_at DESC LIMIT 200"
)
REWARDS = text(
    "SELECT r.id, r.program_id, r.name, r.cost FROM reward r"
    " JOIN loyalty_account a ON a.tenant_id = r.tenant_id AND a.program_id = r.program_id"
    " WHERE a.customer_id = :customer_id AND r.active ORDER BY r.cost, r.id"
)


class SqlCardReader:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def cards(self, customer_id: UUID) -> list[Card]:
        params = {"customer_id": customer_id}
        async with scoped_transaction(self._engine, "app.customer_id", customer_id) as connection:
            accounts = (await connection.execute(CARDS, params)).all()
            rewards = (await connection.execute(REWARDS, params)).all()
        return [
            Card(
                row.id,
                row.tenant_id,
                row.name,
                row.kind,
                row.balance,
                [
                    CardReward(item.id, item.name, item.cost, row.balance >= item.cost)
                    for item in rewards
                    if item.program_id == row.program_id
                ],
                load_design(row),
                row.logo_id,
            )
            for row in accounts
        ]

    async def logo(self, logo_id: UUID) -> bytes | None:
        async with self._engine.connect() as connection:
            content: bytes | None = await connection.scalar(
                text("SELECT content FROM card_logo WHERE id = :id"), {"id": logo_id}
            )
        return content

    async def network_options(self, customer_id: UUID) -> list[Agreement]:
        async with scoped_transaction(self._engine, "app.customer_id", customer_id) as connection:
            rows = await connection.execute(
                text(f"SELECT {FIELDS} FROM network_agreement WHERE status = 'ACTIVE' ORDER BY id")
            )
            return [Agreement(**row._mapping) for row in rows]
