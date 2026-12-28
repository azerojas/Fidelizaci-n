from dataclasses import dataclass
from uuid import UUID

from loyalty.domain.errors import InsufficientBalance


@dataclass(slots=True)
class Account:
    id: UUID
    tenant_id: UUID
    customer_id: UUID
    program_id: UUID
    balance: int
    version: int

    def _apply(self, delta: int) -> int:
        self.balance += delta
        self.version += 1
        return delta

    def earn(self, units: int) -> int:
        if units <= 0:
            raise ValueError("units must be positive")
        return self._apply(units)

    def redeem(self, cost: int) -> int:
        if cost <= 0:
            raise ValueError("cost must be positive")
        if cost > self.balance:
            raise InsufficientBalance
        return self._apply(-cost)

    def reverse(self, earned: int) -> tuple[int, int]:
        if earned <= 0:
            raise ValueError("earned must be positive")
        recovered = min(earned, self.balance)
        if recovered:
            self._apply(-recovered)
        return -recovered, earned - recovered
