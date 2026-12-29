from dataclasses import dataclass
from enum import StrEnum

from loyalty.domain.errors import AmountRequired


class ProgramKind(StrEnum):
    STAMPS = "STAMPS"
    POINTS = "POINTS"
    CASHBACK = "CASHBACK"


@dataclass(frozen=True, slots=True, kw_only=True)
class EarningRule:
    min_amount_cents: int = 0
    max_earnings_per_day: int = 1
    expires_after_days: int | None = None

    @property
    def kind(self) -> ProgramKind:
        raise NotImplementedError

    def _units(self, amount_cents: int | None) -> int:
        raise NotImplementedError

    def units(self, amount_cents: int | None) -> int:
        if amount_cents is None and self.min_amount_cents > 0:
            raise AmountRequired
        if amount_cents is not None and amount_cents < self.min_amount_cents:
            return 0
        return self._units(amount_cents)


@dataclass(frozen=True, slots=True, kw_only=True)
class StampsRule(EarningRule):
    stamps_per_payment: int = 1

    @property
    def kind(self) -> ProgramKind:
        return ProgramKind.STAMPS

    def _units(self, amount_cents: int | None) -> int:
        return self.stamps_per_payment


@dataclass(frozen=True, slots=True, kw_only=True)
class PointsRule(EarningRule):
    cents_per_point: int

    @property
    def kind(self) -> ProgramKind:
        return ProgramKind.POINTS

    def _units(self, amount_cents: int | None) -> int:
        if amount_cents is None:
            raise AmountRequired
        return amount_cents // self.cents_per_point


@dataclass(frozen=True, slots=True, kw_only=True)
class CashbackRule(EarningRule):
    basis_points: int

    @property
    def kind(self) -> ProgramKind:
        return ProgramKind.CASHBACK

    def _units(self, amount_cents: int | None) -> int:
        if amount_cents is None:
            raise AmountRequired
        return amount_cents * self.basis_points // 10_000


RULES: dict[ProgramKind, type[EarningRule]] = {
    ProgramKind.STAMPS: StampsRule,
    ProgramKind.POINTS: PointsRule,
    ProgramKind.CASHBACK: CashbackRule,
}
