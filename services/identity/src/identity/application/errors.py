class ApplicationError(Exception):
    pass


class AuthenticationFailed(ApplicationError):
    pass


class NotFound(ApplicationError):
    pass


class NotAllowed(ApplicationError):
    pass


class EmailUnavailable(ApplicationError):
    pass


class HumanCheckFailed(ApplicationError):
    pass


class InvalidInvitation(ApplicationError):
    pass


class DeliveryFailed(ApplicationError):
    pass
