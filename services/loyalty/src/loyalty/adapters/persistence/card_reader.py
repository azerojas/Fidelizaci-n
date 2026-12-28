from uuid import UUID

from service_kit.db import scoped_transaction
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from loyalty.application.ports.cards import Card, CardReward

CARDS = text(
    "SELECT a.id, a.tenant_id, a.balance, p.id AS program_id, p.name, p.kind"
    " FROM loyalty_account a JOIN program p ON p.tenant_id = a.tenant_id AND p.id = a.program_id"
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
            )
            for row in accounts
        ]
