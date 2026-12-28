from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class EventEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    event_id: UUID = Field(default_factory=uuid7)
    type: str = Field(max_length=80)
    version: int = Field(default=1, ge=1)
    occurred_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    tenant_id: UUID
    aggregate_id: UUID
    aggregate_version: int = Field(ge=0)
    correlation_id: UUID
    causation_id: UUID | None = None
    data: dict[str, Any]
