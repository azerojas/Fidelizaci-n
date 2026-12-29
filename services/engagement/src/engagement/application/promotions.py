from datetime import datetime
from uuid import UUID, uuid7

from engagement.application.ports import Delivery, Promotion, Repository
from engagement.domain.policies import expired, in_control, may_send


async def send_batch(
    repo: Repository, promotion_id: UUID, now: datetime, size: int = 200
) -> tuple[Promotion, list[UUID]] | None:
    if not may_send(now):
        return None
    promotion = await repo.lock_promotion(promotion_id)
    if promotion is None or promotion.status not in ("SCHEDULED", "SENDING"):
        return None
    if expired(promotion.segment, promotion.scheduled_at, now):
        await repo.set_promotion_status(promotion_id, "CANCELLED")
        return None
    audience = await repo.audience(promotion, size)
    if not audience:
        await repo.set_promotion_status(promotion_id, "SENT")
        return None
    await repo.set_promotion_status(promotion_id, "SENDING")
    treated = []
    for customer_id in audience:
        control = promotion.use_control and in_control(promotion_id, customer_id)
        delivery = Delivery(uuid7(), promotion_id, customer_id, control)
        await repo.add_delivery(delivery)
        if control:
            continue
        treated.append(customer_id)
        await repo.add_notice(
            customer_id, "PROMOTION", promotion.title, promotion.body, promotion_id
        )
        data = {"promotion_id": promotion_id, "customer_id": customer_id}
        await repo.emit("promotion.sent", delivery.id, 1, data)
    return promotion, treated


async def record_payment(
    repo: Repository, payment_id: UUID, customer_id: UUID, amount: int, moment: datetime
) -> str:
    await repo.lock(f"payment:{payment_id}")
    if not await repo.add_payment(payment_id, customer_id, amount, moment):
        return "DUPLICATE"
    delivery = await repo.convert(customer_id, payment_id, amount, moment)
    if delivery is None:
        return "RECORDED"
    if not delivery.is_control:
        data = {
            "promotion_id": delivery.promotion_id,
            "customer_id": customer_id,
            "payment_id": payment_id,
            "amount_cents": amount,
        }
        await repo.emit("promotion.converted", delivery.id, 2, data)
    return "CONVERTED"
