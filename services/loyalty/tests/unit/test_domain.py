from datetime import UTC, datetime, timedelta
from uuid import uuid7

import pytest
from hypothesis import given
from hypothesis import strategies as st
from loyalty.domain.entities.account import Account
from loyalty.domain.entities.program import Reward, newly_unlocked
from loyalty.domain.errors import AmountRequired, InsufficientBalance
from loyalty.domain.policies.day import start_of_lima_day
from loyalty.domain.policies.earning import CashbackRule, PointsRule, StampsRule
from loyalty.domain.policies.expiry import Entry, expirable


def account(balance: int = 0) -> Account:
    return Account(uuid7(), uuid7(), uuid7(), uuid7(), balance, 0)


operations = st.lists(
    st.tuples(st.sampled_from(["earn", "redeem", "reverse"]), st.integers(1, 1_000)), max_size=60
)


@given(operations)
def test_balance_equals_ledger_and_is_never_negative(steps: list[tuple[str, int]]) -> None:
    current = account()
    ledger = []
    for kind, amount in steps:
        if kind == "earn":
            ledger.append(current.earn(amount))
        elif kind == "reverse":
            delta, debt = current.reverse(amount)
            assert -delta + debt == amount
            if delta:
                ledger.append(delta)
        elif amount > current.balance:
            before = current.balance
            with pytest.raises(InsufficientBalance):
                current.redeem(amount)
            assert current.balance == before
        else:
            ledger.append(current.redeem(amount))
        assert current.balance == sum(ledger) >= 0
    assert current.version == len(ledger)


@given(st.integers(1, 10**8), st.integers(1, 10**6), st.integers(1, 5_000))
def test_units_never_exceed_the_payment(amount: int, cents: int, points: int) -> None:
    assert PointsRule(cents_per_point=cents).units(amount) * cents <= amount
    assert 0 <= CashbackRule(basis_points=points).units(amount) <= amount // 2


def test_minimum_amount_and_missing_amount() -> None:
    assert StampsRule().units(None) == 1
    assert StampsRule(min_amount_cents=1_000).units(999) == 0
    assert StampsRule(min_amount_cents=1_000).units(1_000) == 1
    for rule in (
        StampsRule(min_amount_cents=1),
        PointsRule(cents_per_point=100),
        CashbackRule(basis_points=100),
    ):
        with pytest.raises(AmountRequired):
            rule.units(None)


def test_reward_unlocks_only_when_crossed() -> None:
    reward = Reward(uuid7(), uuid7(), "Café", 5)
    assert newly_unlocked([reward], 4, 5) == [reward]
    assert newly_unlocked([reward], 5, 6) == []
    assert newly_unlocked([reward], 3, 4) == []


def test_day_starts_at_midnight_in_lima() -> None:
    assert start_of_lima_day(datetime(2027, 1, 15, 4, 59, tzinfo=UTC)) == datetime(
        2027, 1, 14, 5, tzinfo=UTC
    )
    assert start_of_lima_day(datetime(2027, 1, 15, 5, 0, tzinfo=UTC)) == datetime(
        2027, 1, 15, 5, tzinfo=UTC
    )


START = datetime(2027, 1, 1, tzinfo=UTC)


def history(*steps: tuple[str, int]) -> list[Entry]:
    return [
        Entry(kind, delta, uuid7(), START + timedelta(days=index))
        for index, (kind, delta) in enumerate(steps)
    ]


def test_expiry_consumes_oldest_first() -> None:
    entries = history(("EARN", 5), ("EARN", 3), ("REDEEM", -4))
    assert expirable(entries, START + timedelta(hours=1)) == 1
    assert expirable(entries, START + timedelta(days=9)) == 4


def test_reversal_offsets_its_own_earning() -> None:
    old, new = history(("EARN", 5), ("EARN", 3))
    reverse = Entry("REVERSE", -3, new.source_id, START + timedelta(days=3))
    assert expirable([old, new, reverse], START + timedelta(hours=1)) == 5


@given(operations, st.integers(0, 70))
def test_expiry_never_exceeds_balance(steps: list[tuple[str, int]], days: int) -> None:
    balance, entries = 0, []
    for index, (kind, amount) in enumerate(steps):
        delta = amount if kind == "earn" else -min(amount, balance)
        if delta:
            balance += delta
            label = "EARN" if delta > 0 else "REDEEM"
            entries.append(Entry(label, delta, uuid7(), START + timedelta(days=index)))
    units = expirable(entries, START + timedelta(days=days))
    assert 0 <= units <= balance
    assert expirable(entries, START + timedelta(days=100)) == balance
