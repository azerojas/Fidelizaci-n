from dataclasses import dataclass
from uuid import UUID

from loyalty.application.ports.unit_of_work import Movement, UnitOfWorkFactory
from loyalty.domain.events import PointsReversed


@dataclass(frozen=True, slots=True)
class PaymentRefunded:
    event_id: UUID
    tenant_id: UUID
    payment_id: UUID


async def reverse_payment(uow_for: UnitOfWorkFactory, command: PaymentRefunded) -> bool:
    async with uow_for(command.tenant_id) as uow:
        if not await uow.claim_event("loyalty", command.event_id):
            return False
        await uow.lock_source("PAYMENT", command.payment_id)
        if not await uow.void_source("PAYMENT", command.payment_id):
            return False
        earned = await uow.earning("PAYMENT", command.payment_id)
        if earned is None:
            return False
        account = await uow.lock_account_by_id(earned.account_id)
        delta, debt = account.reverse(earned.delta)
        if delta:
            await uow.add_movement(
                Movement(account.id, "REVERSE", delta, "PAYMENT", command.payment_id)
            )
            await uow.save_account(account)
        if debt:
            await uow.add_debt(account.id, debt, "PAYMENT", command.payment_id)
        await uow.emit(
            account,
            PointsReversed(
                account.id,
                account.customer_id,
                "PAYMENT",
                command.payment_id,
                -delta,
                debt,
                account.balance,
            ),
            command.event_id,
        )
        return True
