import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from identity.application.errors import ApplicationError
from identity.application.ports.store import Scopes, Store
from identity.application.ports.tools import Tools
from identity.domain.entities.models import Challenge, Purpose

CODE_TTL = timedelta(minutes=5)
INVITE_TTL = timedelta(hours=24)
SKIPPABLE = (Purpose.CUSTOMER_OTP, Purpose.SIGNUP)


def numeric_code(digits: int = 6) -> str:
    return f"{secrets.randbelow(10**digits):0{digits}d}"


async def issue_code(
    store: Store,
    tools: Tools,
    purpose: Purpose,
    *,
    ttl: timedelta = CODE_TTL,
    digits: int = 6,
    payload: str | None = None,
    tenant_id: UUID | None = None,
    subject_id: UUID | None = None,
) -> tuple[Challenge, str]:
    challenge_id, code = uuid7(), numeric_code(digits)
    challenge = Challenge(
        challenge_id,
        purpose,
        datetime.now(UTC) + ttl,
        tenant_id,
        subject_id,
        tools.index.digest("challenge", f"{challenge_id}:{code}"),
        tools.cipher.seal("challenge", "payload_enc", challenge_id, payload) if payload else None,
    )
    await store.add_challenge(challenge)
    return challenge, code


async def settle(store: Store, tools: Tools, challenge: Challenge | None, code: str) -> bool:
    if challenge is None or challenge.secret_hmac is None:
        return False
    skipped = tools.skip_codes and challenge.purpose in SKIPPABLE
    if skipped or tools.index.matches("challenge", f"{challenge.id}:{code}", challenge.secret_hmac):
        await store.consume_challenge(challenge.id)
        return True
    await store.fail_challenge(challenge.id)
    return False


def payload_of(tools: Tools, challenge: Challenge) -> str:
    assert challenge.payload_enc is not None
    return tools.cipher.open("challenge", "payload_enc", challenge.id, challenge.payload_enc)


async def decide[T](
    scopes: Scopes, failure: type[ApplicationError], work: Callable[[Store], Awaitable[T | None]]
) -> T:
    async with scopes.auth() as store:
        result = await work(store)
    if result is None:
        raise failure
    return result
