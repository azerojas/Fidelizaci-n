from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Entry:
    kind: str
    delta: int
    source_id: UUID
    created_at: datetime


def expirable(entries: list[Entry], cutoff: datetime) -> int:
    lots: list[tuple[Entry, int]] = []
    for entry in entries:
        if entry.delta > 0:
            lots.append((entry, entry.delta))
            continue
        pending = -entry.delta
        if entry.kind == "REVERSE":
            lots.sort(key=lambda lot: (lot[0].source_id != entry.source_id, lot[0].created_at))
        remaining = []
        for lot, units in lots:
            used = min(units, pending)
            pending -= used
            if units > used:
                remaining.append((lot, units - used))
        lots = sorted(remaining, key=lambda lot: lot[0].created_at)
    return sum(units for lot, units in lots if lot.created_at < cutoff)
