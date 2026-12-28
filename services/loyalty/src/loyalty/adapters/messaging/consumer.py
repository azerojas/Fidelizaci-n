import logging
from uuid import UUID

from opentelemetry import metrics
from pydantic import BaseModel, ConfigDict, Field
from service_kit.events import EventEnvelope

from loyalty.application.commands.grant import PaymentMatched, grant_for_payment
from loyalty.application.commands.reverse import PaymentRefunded, reverse_payment
from loyalty.application.ports.unit_of_work import UnitOfWorkFactory

logger = logging.getLogger("loyalty.consumer")
events_processed = metrics.get_meter("loyalty").create_counter("loyalty.events.processed")


class PaymentMatchedData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    payment_id: UUID
    customer_id: UUID
    amount_cents: int = Field(gt=0)
    currency: str = Field(pattern="^PEN$")


class PaymentRefundedData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    payment_id: UUID


async def handle_event(uow_for: UnitOfWorkFactory, event: EventEnvelope) -> str:
    match (event.type, event.version):
        case ("payment.matched", 1):
            matched = PaymentMatchedData.model_validate(event.data)
            result = await grant_for_payment(
                uow_for,
                PaymentMatched(
                    event.event_id,
                    event.tenant_id,
                    matched.payment_id,
                    matched.customer_id,
                    matched.amount_cents,
                ),
            )
            outcome = result.outcome.value
        case ("payment.refunded", 1):
            refunded = PaymentRefundedData.model_validate(event.data)
            reversed_ = await reverse_payment(
                uow_for, PaymentRefunded(event.event_id, event.tenant_id, refunded.payment_id)
            )
            outcome = "REVERSED" if reversed_ else "NO_MOVEMENT"
        case ("payment.matched" | "payment.refunded", _):
            raise ValueError("Versión de evento no soportada")
        case _:
            outcome = "IGNORED"
    events_processed.add(1, {"type": event.type, "outcome": outcome})
    logger.info("event_processed", extra={"event_id": event.event_id, "event_type": event.type})
    return outcome
