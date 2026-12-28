class DomainError(Exception):
    pass


class InvalidPhone(DomainError):
    pass


class WeakPassword(DomainError):
    pass


class WeakPin(DomainError):
    pass
