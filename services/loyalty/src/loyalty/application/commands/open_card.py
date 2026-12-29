from uuid import UUID

from loyalty.application.ports.unit_of_work import LoyaltyUnitOfWork


async def open_card(uow: LoyaltyUnitOfWork, customer_id: UUID) -> None:
    program = await uow.active_program()
    if program is not None:
        await uow.open_account(customer_id, program.id)
