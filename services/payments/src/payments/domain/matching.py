import re
import unicodedata
from dataclasses import dataclass
from uuid import UUID

ALIAS_THRESHOLD = 3


@dataclass(frozen=True, slots=True)
class Candidate:
    intent_id: UUID
    customer_id: UUID
    known_payer: bool


@dataclass(frozen=True, slots=True)
class Decision:
    status: str
    customer_id: UUID | None = None
    intent_id: UUID | None = None


def normalize_name(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z ]", " ", plain).split())


def decide(
    candidates: list[Candidate],
    reference: UUID | None,
    alias_customer: UUID | None,
    stamp_without_scan: bool,
) -> Decision:
    referenced = [item for item in candidates if item.intent_id == reference]
    if referenced:
        return Decision("MATCHED", referenced[0].customer_id, referenced[0].intent_id)
    if len(candidates) == 1 and candidates[0].known_payer:
        return Decision("MATCHED", candidates[0].customer_id, candidates[0].intent_id)
    if candidates:
        return Decision("REVIEW")
    if alias_customer and stamp_without_scan:
        return Decision("MATCHED", alias_customer)
    return Decision("UNMATCHED")
