from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

from payments.application.errors import InvalidState, NotFound, SelfAssignment
from payments.application.ports import Cipher, Index, Repository
from payments.domain.matching import ALIAS_THRESHOLD, decide, normalize_name
from payments.domain.models import Intent, NormalizedPayment, Payment, Source

INTENT_TTL = timedelta(minutes=10)
CLAIM_WINDOW = timedelta(hours=24)


async def _publish_match(repo: Repository, payment: Payment) -> None:
    data: dict[str, object] = {
        "payment_id": payment.id,
        "customer_id": payment.customer_id,
        "amount_cents": payment.amount_cents,
        "currency": "PEN",
        "branch_id": payment.branch_id,
    }
    if payment.booking_id:
        data["booking_id"] = payment.booking_id
    await repo.emit("payment.matched", payment.id, payment.version, data)


async def _ask_review(repo: Repository, payment: Payment, version: int) -> None:
    data = {"payment_id": payment.id, "branch_id": payment.branch_id}
    await repo.emit("payment.needs_review", payment.id, version, data)


async def _already_approved(repo: Repository, payment: Payment, alias: UUID | None) -> bool:
    found = await repo.approved_by_hand(
        payment.branch_id, payment.amount_cents, payment.occurred_at
    )
    if found is None or alias not in (None, found[1]):
        return False
    await repo.settle(payment.id, "DUPLICATE", None, None)
    await repo.mark_repeat(payment.id, found[0])
    return True


async def _match(repo: Repository, payment: Payment, reference: UUID | None) -> Payment:
    await repo.lock(f"match:{payment.branch_id}:{payment.amount_cents}")
    candidates = await repo.candidates(
        payment.branch_id, payment.amount_cents, payment.occurred_at, payment.payer_name_hmac
    )
    alias = (
        await repo.verified_alias(payment.payer_name_hmac, ALIAS_THRESHOLD)
        if payment.payer_name_hmac
        else None
    )
    decision = decide(candidates, reference, alias, await repo.stamp_without_scan())
    if not candidates and await _already_approved(repo, payment, alias):
        return replace(payment, status="DUPLICATE")
    intent = await repo.intent(decision.intent_id) if decision.intent_id else None
    booking_id = intent.booking_id if intent else None
    version = await repo.settle(payment.id, decision.status, decision.customer_id, booking_id)
    result = replace(
        payment,
        status=decision.status,
        customer_id=decision.customer_id,
        booking_id=booking_id,
        version=version,
    )
    if decision.status == "MATCHED" and decision.customer_id:
        if intent:
            await repo.close_intent(intent.id)
            if payment.payer_name_hmac and reference is None:
                await repo.confirm_alias(payment.payer_name_hmac, decision.customer_id)
        await _publish_match(repo, result)
    elif decision.status == "REVIEW":
        await _ask_review(repo, payment, version)
    return result


async def receive(
    repo: Repository, cipher: Cipher, index: Index, source: Source, item: NormalizedPayment
) -> str:
    name = normalize_name(item.payer_name) if item.payer_name else ""
    payment_id = uuid7()
    payment = Payment(
        payment_id,
        source.branch_id,
        item.wallet,
        item.amount_cents,
        "RECEIVED",
        None,
        cipher.seal("payment_event", "payer_name_enc", payment_id, item.payer_name or "")
        if name
        else None,
        index.digest("payer-name", name) if name else None,
        item.occurred_at,
        0,
    )
    number = (item.operation_number or "").strip().lower()
    operation = index.digest("operation", number) if number else None
    if operation:
        await repo.lock(f"operation:{operation.hex()}")
        existing = await repo.payment_by_operation(item.wallet, operation)
        if existing is not None:
            if not source.is_primary or existing.status != "REVIEW" or existing.customer_id:
                return "DUPLICATE"
            return (await _match(repo, existing, item.intent_id)).status
    if not await repo.add_payment(
        payment, f"{source.kind}:{source.id}", item.external_id, operation
    ):
        return "DUPLICATE"
    if not source.is_primary:
        await repo.lock(f"match:{payment.branch_id}:{payment.amount_cents}")
        if await _already_approved(repo, payment, None):
            return "DUPLICATE"
        version = await repo.settle(payment.id, "REVIEW", None, None)
        await _ask_review(repo, payment, version)
        return "REVIEW"
    return (await _match(repo, payment, item.intent_id)).status


async def create_intent(
    repo: Repository,
    branch_id: UUID,
    customer_id: UUID,
    amount_cents: int,
    booking_id: UUID | None = None,
    expires_at: datetime | None = None,
    cash: bool = False,
) -> Intent:
    now = datetime.now(UTC)
    intent = Intent(
        uuid7(),
        branch_id,
        customer_id,
        amount_cents,
        "OPEN",
        expires_at or now + INTENT_TTL,
        booking_id,
        cash,
    )
    if cash:
        await repo.lock(f"requests:{branch_id}:{customer_id}")
        await repo.cancel_cash(branch_id, customer_id)
    else:
        await repo.lock(f"match:{branch_id}:{amount_cents}")
    await repo.add_intent(intent, now)
    return intent


async def claim_payment(
    repo: Repository, branch_id: UUID, customer_id: UUID, amount_cents: int
) -> int:
    await repo.lock(f"match:{branch_id}:{amount_cents}")
    since = datetime.now(UTC) - CLAIM_WINDOW
    found = await repo.unmatched(branch_id, amount_cents, since)
    for payment_id in found:
        await repo.add_claim(payment_id, customer_id)
    return len(found)


async def confirm(
    repo: Repository,
    actor_id: UUID,
    actor_customer_id: UUID | None,
    branch_id: UUID | None,
    payment_id: UUID,
    customer_id: UUID,
) -> Payment:
    payment = await repo.lock_payment(payment_id)
    if payment is None or payment.branch_id != branch_id:
        raise NotFound
    if actor_customer_id == customer_id:
        raise SelfAssignment
    if payment.status not in ("REVIEW", "UNMATCHED"):
        raise InvalidState
    await repo.lock(f"match:{payment.branch_id}:{payment.amount_cents}")
    candidates = await repo.candidates(
        payment.branch_id, payment.amount_cents, payment.occurred_at, payment.payer_name_hmac
    )
    intent_id = next((c.intent_id for c in candidates if c.customer_id == customer_id), None)
    if intent_id is None and customer_id not in await repo.claims(payment_id):
        raise NotFound
    intent = await repo.intent(intent_id) if intent_id else None
    booking_id = intent.booking_id if intent else None
    version = await repo.settle(payment.id, "MATCHED", customer_id, booking_id)
    if intent:
        await repo.close_intent(intent.id)
    if payment.payer_name_hmac:
        await repo.confirm_alias(payment.payer_name_hmac, customer_id)
    result = replace(
        payment, status="MATCHED", customer_id=customer_id, booking_id=booking_id, version=version
    )
    await repo.audit(actor_id, "payment.confirm", payment_id)
    await _publish_match(repo, result)
    return result


async def _pending(repo: Repository, branch_id: UUID | None, intent_id: UUID) -> Intent:
    seen = await repo.intent(intent_id)
    if seen is None or seen.branch_id != branch_id or seen.booking_id:
        raise NotFound
    await repo.lock(f"requests:{seen.branch_id}:{seen.customer_id}")
    if not seen.cash:
        await repo.lock(f"match:{seen.branch_id}:{seen.amount_cents}")
    intent = await repo.lock_intent(intent_id)
    if intent is None or intent.status != "OPEN" or intent.expires_at <= datetime.now(UTC):
        raise InvalidState
    return intent


async def approve_request(
    repo: Repository,
    actor_id: UUID,
    actor_customer_id: UUID | None,
    branch_id: UUID | None,
    intent_id: UUID,
) -> Payment:
    intent = await _pending(repo, branch_id, intent_id)
    if actor_customer_id == intent.customer_id:
        raise SelfAssignment
    if not intent.cash and await repo.has_arrived(intent.id):
        raise InvalidState
    wallet = "cash" if intent.cash else "hand"
    payment = Payment(
        uuid7(),
        intent.branch_id,
        wallet,
        intent.amount_cents,
        "MATCHED",
        intent.customer_id,
        None,
        None,
        datetime.now(UTC),
        1,
    )
    if not await repo.add_payment(payment, wallet, str(intent.id), None):
        raise InvalidState
    await repo.close_intent(intent.id)
    await repo.cancel_requests(intent.branch_id, intent.customer_id)
    await repo.audit(actor_id, "request.approve", payment.id)
    await _publish_match(repo, payment)
    return payment


async def reject_request(
    repo: Repository, actor_id: UUID, branch_id: UUID | None, intent_id: UUID
) -> None:
    intent = await _pending(repo, branch_id, intent_id)
    await repo.close_intent(intent.id, "CANCELLED")
    await repo.audit(actor_id, "request.reject", intent.id)


async def refund(repo: Repository, actor_id: UUID, payment_id: UUID) -> Payment:
    payment = await repo.lock_payment(payment_id)
    if payment is None:
        raise NotFound
    if payment.status == "REFUNDED":
        return payment
    version = await repo.settle(payment_id, "REFUNDED", payment.customer_id, payment.booking_id)
    await repo.audit(actor_id, "payment.refund", payment_id)
    await repo.emit("payment.refunded", payment_id, version, {"payment_id": payment_id})
    return replace(payment, status="REFUNDED", version=version)
