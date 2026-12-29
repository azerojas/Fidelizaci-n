from datetime import datetime
from uuid import UUID, uuid7

from loyalty.application.ports.unit_of_work import LoyaltyUnitOfWork, Movement
from loyalty.domain.events import PointsExpired
from loyalty.domain.policies.expiry import expirable


async def expire_account(uow: LoyaltyUnitOfWork, account_id: UUID, cutoff: datetime) -> int:
    account = await uow.lock_account_by_id(account_id)
    units = min(expirable(await uow.entries(account_id), cutoff), account.balance)
    if units == 0:
        return 0
    delta = account.redeem(units)
    await uow.add_movement(Movement(account_id, "EXPIRE", delta, "EXPIRY", uuid7()))
    await uow.save_account(account)
    await uow.emit(account, PointsExpired(account_id, account.customer_id, units, account.balance))
    return units
