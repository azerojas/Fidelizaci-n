import json
from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from service_kit.auth import Actor
from service_kit.idempotency import run_once
from service_kit.platform import IdempotencyKey

from identity.adapters.http import schemas as s
from identity.adapters.http.security import Services, guard, services
from identity.application.commands import customers, management, staff_auth
from identity.application.errors import NotAllowed, NotFound
from identity.application.ports.store import Store
from identity.application.queries.profile import business_branches, customer_profile, whatsapp_link
from identity.domain.policies.roles import can_manage

router = APIRouter(prefix="/v1")
Deps = Annotated[Services, Depends(services)]
Own = Annotated[Actor, Depends(guard("profile:own", 30))]


async def once[T: BaseModel](
    deps: Services,
    actor: Actor,
    route: str,
    key: str,
    body: BaseModel,
    output: type[T],
    operation: Callable[[Store], Awaitable[object]],
) -> T:
    content = json.dumps(body.model_dump(mode="json"), sort_keys=True)
    digest = deps.tools.index.digest("idempotency", content).hex()
    scope = deps.scopes.tenant(actor.tenant)
    return await run_once(scope, actor.tenant, actor.id, route, key, digest, output, operation)


@router.get("/business")
async def business(
    deps: Deps, actor: Annotated[Actor, Depends(guard("business:read", 60))]
) -> s.BusinessOutput:
    async with deps.scopes.tenant(actor.tenant) as store:
        tenant = await store.tenant(actor.tenant)
    if tenant is None:
        raise NotFound
    return s.BusinessOutput.model_validate(tenant)


@router.get("/branches")
async def list_branches(
    deps: Deps, actor: Annotated[Actor, Depends(guard("business:read", 60))]
) -> list[s.BranchOutput]:
    async with deps.scopes.tenant(actor.tenant) as store:
        return [s.BranchOutput.model_validate(item) for item in await store.branches(actor.tenant)]


@router.post("/branches", status_code=201)
async def create_branch(
    body: s.BranchInput,
    key: IdempotencyKey,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("branches:write", 20))],
) -> s.BranchOutput:
    async def operation(store: Store) -> object:
        return await management.create_branch(store, actor.tenant, actor.id, body.name)

    return await once(deps, actor, "POST /branches", key, body, s.BranchOutput, operation)


@router.post("/branches/{branch_id}/rotate-code")
async def rotate_code(
    branch_id: UUID,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("branches:write", 20))],
) -> s.BranchOutput:
    async with deps.scopes.tenant(actor.tenant) as store:
        return s.BranchOutput.model_validate(
            await management.rotate_branch_code(store, actor.tenant, actor.id, branch_id)
        )


@router.get("/staff")
async def list_staff(
    deps: Deps, actor: Annotated[Actor, Depends(guard("staff:read", 60))]
) -> list[s.StaffOutput]:
    async with deps.scopes.tenant(actor.tenant) as store:
        return [s.StaffOutput.model_validate(item) for item in await store.staff_list(actor.tenant)]


@router.post("/staff", status_code=201)
async def create_staff(
    body: s.StaffInput,
    key: IdempotencyKey,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("staff:write", 20))],
) -> s.StaffOutput:
    if not can_manage(actor.role, body.role):
        raise NotAllowed

    async def operation(store: Store) -> object:
        if isinstance(body, s.AdminInput):
            return await management.create_admin(
                store, deps.tools, actor.tenant, actor.id, body.name, body.email
            )
        return await management.create_cashier(
            store, deps.tools, actor.tenant, actor.id, body.name, body.branch_id, body.phone
        )

    return await once(deps, actor, "POST /staff", key, body, s.StaffOutput, operation)


@router.post("/staff/{staff_id}/invitation")
async def invite_staff(
    staff_id: UUID,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("staff:write", 20))],
) -> s.StaffInvitationOutput:
    challenge, code = await management.invite_staff(
        deps.scopes, deps.tools, actor.tenant, actor.id, actor.role, staff_id
    )
    return s.StaffInvitationOutput(
        challenge_id=challenge.id, expires_at=challenge.expires_at, activation_code=code
    )


@router.post("/staff/{staff_id}/disable", status_code=204)
async def disable_staff(
    staff_id: UUID,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("staff:write", 20))],
) -> None:
    async with deps.scopes.tenant(actor.tenant) as store:
        await management.disable_staff(store, actor.tenant, actor.id, actor.role, staff_id)


@router.get("/devices")
async def list_devices(
    deps: Deps, actor: Annotated[Actor, Depends(guard("devices:read", 60))]
) -> list[s.DeviceOutput]:
    async with deps.scopes.tenant(actor.tenant) as store:
        return [s.DeviceOutput.model_validate(item) for item in await store.devices(actor.tenant)]


@router.post("/devices/enrollments", status_code=201)
async def create_enrollment(
    body: s.EnrollmentInput,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("devices:write", 20))],
) -> s.EnrollmentOutput:
    async with deps.scopes.tenant(actor.tenant) as store:
        code, expires_at = await management.create_enrollment(
            store, deps.tools, actor.tenant, actor.id, body.branch_id, body.name
        )
    return s.EnrollmentOutput(code=code, expires_at=expires_at)


@router.post("/devices/{device_id}/revoke", status_code=204)
async def revoke_device(
    device_id: UUID,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("devices:write", 20))],
) -> None:
    async with deps.scopes.tenant(actor.tenant) as store:
        await management.revoke_device(store, actor.tenant, actor.id, device_id)


@router.get("/me")
async def me(deps: Deps, actor: Own) -> s.ProfileOutput:
    return s.ProfileOutput.model_validate(await customer_profile(deps.scopes, deps.tools, actor.id))


@router.post("/me/businesses")
async def join_business(body: s.JoinInput, deps: Deps, actor: Own) -> s.JoinOutput:
    return s.JoinOutput(
        tenant_id=await customers.join_business(deps.scopes, actor.id, body.branch_code)
    )


@router.put("/me/consents/marketing", status_code=204)
async def set_marketing(body: s.ConsentInput, deps: Deps, actor: Own) -> None:
    await customers.set_consent(
        deps.scopes, actor.id, body.tenant_id, "MARKETING", body.granted, body.policy_version
    )


@router.put("/me/consents/location", status_code=204)
async def set_location(body: s.ConsentInput, deps: Deps, actor: Own) -> None:
    await customers.set_consent(
        deps.scopes, actor.id, body.tenant_id, "LOCATION", body.granted, body.policy_version
    )


@router.post("/me/erase", status_code=204)
async def erase(body: s.EraseInput, deps: Deps, actor: Own) -> None:
    await customers.erase_customer(deps.scopes, deps.tools, actor.id, body.challenge_id, body.code)


@router.get("/me/businesses/{tenant_id}/branches")
async def my_business_branches(
    tenant_id: UUID, deps: Deps, actor: Own
) -> list[s.BranchAccessOutput]:
    found = await business_branches(deps.scopes, deps.tools, actor.id, tenant_id)
    return [
        s.BranchAccessOutput(id=item.id, name=item.name, branch_token=token)
        for item, token in found
    ]


@router.post("/recovery-codes")
async def recovery_codes(
    deps: Deps, actor: Annotated[Actor, Depends(guard("business:read", 5))]
) -> s.RecoveryCodesOutput:
    codes = await staff_auth.create_recovery_codes(deps.scopes, deps.tools, actor.tenant, actor.id)
    return s.RecoveryCodesOutput(codes=codes)


@router.post("/customers/{customer_id}/whatsapp-link")
async def customer_whatsapp(
    customer_id: UUID,
    body: s.WhatsappInput,
    deps: Deps,
    actor: Annotated[Actor, Depends(guard("staff:write", 30))],
) -> s.LinkOutput:
    url = await whatsapp_link(
        deps.scopes, deps.tools, actor.tenant, actor.id, customer_id, body.message
    )
    return s.LinkOutput(url=url)
