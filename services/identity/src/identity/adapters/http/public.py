from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy import text

from identity.adapters.http import schemas as s
from identity.adapters.http.security import DAY, QUARTER, Services, limit, limit_ip, services
from identity.application.commands import customers, sessions, staff_auth
from identity.application.errors import HumanCheckFailed, NotFound
from identity.domain.policies.contact import normalize_email, normalize_phone

router = APIRouter(prefix="/v1")
health = APIRouter(prefix="/health", include_in_schema=False)
Deps = Annotated[Services, Depends(services)]


@router.post("/auth/otp", status_code=202)
async def request_otp(body: s.OtpInput, request: Request, deps: Deps) -> s.ChallengeOutput:
    ip = await limit_ip(request, "otp", 10, QUARTER)
    phone = normalize_phone(body.phone)
    if not await deps.tools.human.passes(body.human_token, ip):
        raise HumanCheckFailed
    await limit(request, "otp-phone", phone, 3, QUARTER)
    await limit(request, "otp-phone-day", phone, 10, DAY)
    await deps.limiter.check("otp-global", deps.otp_daily_cap, DAY)
    challenge = await customers.request_otp(deps.scopes, deps.tools, phone)
    return s.ChallengeOutput(challenge_id=challenge.id, expires_at=challenge.expires_at)


@router.post("/auth/otp/verify")
async def verify_otp(body: s.OtpVerifyInput, request: Request, deps: Deps) -> s.SessionOutput:
    await limit_ip(request, "otp-verify", 30, QUARTER)
    session = await customers.verify_otp(
        deps.scopes,
        deps.tools,
        body.challenge_id,
        body.code,
        body.accepted_policy_version,
        body.branch_code,
    )
    return s.SessionOutput.model_validate(session)


@router.post("/auth/signup", status_code=202)
async def signup(body: s.SignupInput, request: Request, deps: Deps) -> s.ChallengeOutput:
    ip = await limit_ip(request, "signup", 10, QUARTER)
    if not await deps.tools.human.passes(body.human_token, ip):
        raise HumanCheckFailed
    await limit(request, "signup-email", normalize_email(body.email), 3, QUARTER)
    challenge = await staff_auth.request_signup(
        deps.scopes, deps.tools, body.business_name, body.category, body.owner_name, body.email
    )
    return s.ChallengeOutput(challenge_id=challenge.id, expires_at=challenge.expires_at)


@router.post("/auth/signup/complete", status_code=201)
async def complete_signup(body: s.SignupCompleteInput, request: Request, deps: Deps) -> s.MfaOutput:
    await limit_ip(request, "signup-complete", 20, QUARTER)
    step = await staff_auth.complete_signup(
        deps.scopes, deps.tools, body.challenge_id, body.code, body.password
    )
    return s.MfaOutput.model_validate(step)


@router.post("/auth/login")
async def login(body: s.LoginInput, request: Request, deps: Deps) -> s.MfaOutput:
    await limit_ip(request, "login", 20, QUARTER)
    await limit(request, "login-email", normalize_email(body.email), 5, QUARTER)
    step = await staff_auth.login(deps.scopes, deps.tools, body.email, body.password)
    return s.MfaOutput.model_validate(step)


@router.post("/auth/totp")
async def verify_totp(body: s.TotpInput, request: Request, deps: Deps) -> s.SessionOutput:
    await limit_ip(request, "totp", 30, QUARTER)
    session = await staff_auth.verify_totp(deps.scopes, deps.tools, body.challenge_id, body.code)
    return s.SessionOutput.model_validate(session)


@router.post("/auth/invitations/accept")
async def accept_invitation(body: s.InvitationInput, request: Request, deps: Deps) -> s.MfaOutput:
    await limit_ip(request, "invitation", 20, QUARTER)
    step = await staff_auth.accept_invitation(
        deps.scopes, deps.tools, body.challenge_id, body.code, body.password
    )
    return s.MfaOutput.model_validate(step)


@router.post("/auth/devices", status_code=201)
async def enroll_device(
    body: s.DeviceInput, request: Request, deps: Deps
) -> s.EnrolledDeviceOutput:
    await limit_ip(request, "device", 10, QUARTER)
    device, token = await staff_auth.enroll_device(deps.scopes, deps.tools, body.code)
    return s.EnrolledDeviceOutput(device_id=device.id, device_token=token)


@router.post("/auth/cashier/activate")
async def activate_cashier(
    body: s.CashierActivateInput, request: Request, deps: Deps
) -> s.SessionOutput:
    await limit_ip(request, "cashier", 120, QUARTER)
    await limit(request, "cashier-device", body.device_token, 30, QUARTER)
    session = await staff_auth.activate_cashier(
        deps.scopes, deps.tools, body.device_token, body.login_code, body.code, body.pin
    )
    return s.SessionOutput.model_validate(session)


@router.post("/auth/cashier")
async def login_cashier(body: s.CashierLoginInput, request: Request, deps: Deps) -> s.SessionOutput:
    await limit_ip(request, "cashier", 120, QUARTER)
    await limit(request, "cashier-device", body.device_token, 30, QUARTER)
    session = await staff_auth.login_cashier(
        deps.scopes, deps.tools, body.device_token, body.login_code, body.pin
    )
    return s.SessionOutput.model_validate(session)


@router.post("/auth/refresh")
async def refresh(body: s.RefreshInput, request: Request, deps: Deps) -> s.SessionOutput:
    await limit_ip(request, "refresh", 120)
    await limit(request, "refresh-token", body.refresh_token, 30, 60)
    session = await sessions.refresh_session(deps.scopes, deps.tools, body.refresh_token)
    return s.SessionOutput.model_validate(session)


@router.post("/auth/logout", status_code=204)
async def logout(body: s.RefreshInput, request: Request, deps: Deps) -> None:
    await limit_ip(request, "logout", 60)
    await sessions.end_session(deps.scopes, deps.tools, body.refresh_token)


@router.get("/public/branches/{code}")
async def public_branch(
    code: Annotated[str, Path(pattern="^[0-9a-f]{16}$")], request: Request, deps: Deps
) -> s.PublicBranchOutput:
    await limit_ip(request, "branch", 60)
    async with deps.scopes.auth() as store:
        branch = await store.branch_by_code(code)
        tenant = await store.tenant(branch.tenant_id) if branch else None
    if branch is None or tenant is None:
        raise NotFound
    return s.PublicBranchOutput(business_name=tenant.name, branch_name=branch.name)


@health.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@health.get("/ready")
async def ready(deps: Deps) -> dict[str, str]:
    async with deps.engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return {"status": "ok"}
