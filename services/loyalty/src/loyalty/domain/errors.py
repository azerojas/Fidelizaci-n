class DomainError(Exception):
    pass


class InsufficientBalance(DomainError):
    pass


class AmountRequired(DomainError):
    pass
