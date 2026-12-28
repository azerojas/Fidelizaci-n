from contextvars import ContextVar
from uuid import UUID, uuid7

_correlation_id: ContextVar[UUID | None] = ContextVar("correlation_id", default=None)


def set_correlation_id(value: UUID) -> None:
    _correlation_id.set(value)


def current_correlation_id() -> UUID:
    value = _correlation_id.get()
    if value is None:
        value = uuid7()
        _correlation_id.set(value)
    return value
