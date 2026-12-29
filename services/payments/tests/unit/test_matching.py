from uuid import uuid7

import pytest
from hypothesis import given
from hypothesis import strategies as st
from payments.adapters.sources import to_cents
from payments.domain.matching import Candidate, decide, normalize_name


def candidate(known: bool) -> Candidate:
    return Candidate(uuid7(), uuid7(), known)


def test_reference_wins() -> None:
    items = [candidate(False), candidate(True)]
    decision = decide(items, items[0].intent_id, None, False)
    assert (decision.status, decision.customer_id) == ("MATCHED", items[0].customer_id)


def test_single_known_payer_is_automatic() -> None:
    assert decide([candidate(True)], None, None, False).status == "MATCHED"


def test_alias_needs_permission() -> None:
    customer = uuid7()
    assert decide([], None, customer, False).status == "UNMATCHED"
    assert decide([], None, customer, True).customer_id == customer


@given(st.lists(st.booleans(), min_size=2, max_size=6), st.booleans())
def test_ambiguity_is_never_automatic(known: list[bool], scanless: bool) -> None:
    decision = decide([candidate(item) for item in known], None, uuid7(), scanless)
    assert decision.status == "REVIEW" and decision.customer_id is None


def test_unknown_payer_goes_to_review() -> None:
    assert decide([candidate(False)], None, uuid7(), True).status == "REVIEW"


def test_names_are_normalized() -> None:
    assert normalize_name("  José  PÉREZ-G. ") == normalize_name("jose perez g")


@pytest.mark.parametrize(
    ("value", "unit", "cents"),
    [("25", "soles", 2500), ("25.5", "soles", 2550), (0.29, "soles", 29), (2500, "cents", 2500)],
)
def test_amounts_are_exact(value: object, unit: str, cents: int) -> None:
    assert to_cents(value, unit) == cents


@pytest.mark.parametrize("value", ["-1", "1.234", "1e5", "NaN", "", "1,5"])
def test_invalid_amounts(value: str) -> None:
    with pytest.raises(ValueError, match="amount"):
        to_cents(value, "soles")
