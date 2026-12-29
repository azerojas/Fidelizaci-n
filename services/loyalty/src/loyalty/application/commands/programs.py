from dataclasses import dataclass, replace
from uuid import UUID, uuid4, uuid7

from loyalty.application.errors import ProgramKindChanged, ProgramNotFound, VersionConflict
from loyalty.application.ports.unit_of_work import LoyaltyUnitOfWork
from loyalty.domain.entities.design import CardDesign
from loyalty.domain.entities.program import Program, ProgramStatus, Reward
from loyalty.domain.policies.earning import EarningRule


@dataclass(frozen=True, slots=True)
class ProgramData:
    name: str
    rule: EarningRule
    status: ProgramStatus
    design: CardDesign | None = None


async def create_program(uow: LoyaltyUnitOfWork, actor_id: UUID, data: ProgramData) -> Program:
    design = data.design or CardDesign()
    program = Program(uuid7(), uow.tenant_id, data.name, data.rule, data.status, 1, design)
    await uow.add_program(program)
    await uow.audit(actor_id, "program.create", program.id, {"status": data.status})
    return program


async def update_program(
    uow: LoyaltyUnitOfWork,
    actor_id: UUID,
    program_id: UUID,
    expected_version: int,
    data: ProgramData,
) -> Program:
    current = await uow.lock_program(program_id)
    if current is None:
        raise ProgramNotFound
    if current.version != expected_version:
        raise VersionConflict
    if current.rule.kind != data.rule.kind:
        raise ProgramKindChanged
    program = replace(
        current,
        name=data.name,
        rule=data.rule,
        status=data.status,
        version=current.version + 1,
        design=data.design or current.design,
    )
    await uow.save_program(program)
    await uow.audit(
        actor_id,
        "program.update",
        program.id,
        {"version": program.version, "status": program.status},
    )
    return program


async def set_logo(uow: LoyaltyUnitOfWork, actor_id: UUID, content: bytes) -> UUID:
    logo_id = uuid4()
    await uow.save_logo(logo_id, content)
    await uow.audit(actor_id, "logo.update", logo_id, {})
    return logo_id


async def remove_logo(uow: LoyaltyUnitOfWork, actor_id: UUID) -> None:
    logo_id = await uow.logo_id()
    if logo_id is not None:
        await uow.delete_logo()
        await uow.audit(actor_id, "logo.delete", logo_id, {})


async def add_reward(
    uow: LoyaltyUnitOfWork, actor_id: UUID, program_id: UUID, name: str, cost: int
) -> Reward:
    if await uow.lock_program(program_id) is None:
        raise ProgramNotFound
    reward = Reward(uuid7(), program_id, name, cost)
    await uow.add_reward(reward)
    await uow.audit(actor_id, "reward.create", reward.id, {"cost": cost})
    return reward
