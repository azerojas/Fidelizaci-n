from dataclasses import asdict
from typing import Any

from loyalty.domain.policies.earning import RULES, EarningRule, ProgramKind


def dump_rule(rule: EarningRule) -> dict[str, Any]:
    return asdict(rule)


def load_rule(kind: str, data: dict[str, Any]) -> EarningRule:
    return RULES[ProgramKind(kind)](**data)
