from identity.domain.entities.models import Role

MANAGES = {
    Role.OWNER: frozenset({Role.ADMIN, Role.CASHIER}),
    Role.ADMIN: frozenset({Role.CASHIER}),
}


def can_manage(actor: str, target: str) -> bool:
    return target in MANAGES.get(Role(actor), frozenset())
