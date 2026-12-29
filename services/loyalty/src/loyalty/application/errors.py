class ApplicationError(Exception):
    pass


class TokenAlreadyUsed(ApplicationError):
    pass


class InvalidToken(ApplicationError):
    pass


class NoActiveProgram(ApplicationError):
    pass


class InvalidImage(ApplicationError):
    pass


class LogoNotFound(ApplicationError):
    pass


class ProgramNotFound(ApplicationError):
    pass


class RewardNotFound(ApplicationError):
    pass


class VersionConflict(ApplicationError):
    pass


class ProgramKindChanged(ApplicationError):
    pass


class ActiveProgramExists(ApplicationError):
    pass


class SelfAssignment(ApplicationError):
    pass


class DailyLimitReached(ApplicationError):
    pass


class NothingToGrant(ApplicationError):
    pass


class BranchRequired(ApplicationError):
    pass


class AgreementNotFound(ApplicationError):
    pass


class AgreementExists(ApplicationError):
    pass


class ExposureExceeded(ApplicationError):
    pass


class DebtNotFound(ApplicationError):
    pass
